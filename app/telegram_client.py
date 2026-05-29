from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path
from typing import Any

from telethon import TelegramClient, events
from telethon.errors import RPCError

from app.config import Settings
from app.formatter import format_notification, short_media_caption
from app.models import NotificationContext, StoredMessage
from app.storage import Storage

logger = logging.getLogger(__name__)

SUPPORTED_DOWNLOAD_MEDIA = {"photo", "video", "audio"}


class TelegramTargetMonitor:
    def __init__(self, settings: Settings, storage: Storage) -> None:
        self.settings = settings
        self.storage = storage
        self.client = TelegramClient(
            settings.telegram_session_name,
            settings.telegram_api_id,
            settings.telegram_api_hash,
        )
        self.source_entity: Any | None = None
        self.destination_entity: Any | None = None
        self.notifier_client: TelegramClient | None = None
        self.target_user_id: int | None = None

    async def run(self) -> None:
        logger.info("starting Telegram target monitor")
        self.storage.init_db()

        await self.client.start()
        me = await self.client.get_me()
        if getattr(me, "bot", False):
            raise RuntimeError(
                "This session is authorized as a bot. Recreate TELEGRAM_SESSION_NAME with a regular Telegram user account."
            )
        logger.info("Telegram client connected as user_id=%s", getattr(me, "id", None))

        self.source_entity = await self.client.get_entity(_entity_ref(self.settings.source_chat))
        await self._start_notifier_client()
        self.target_user_id = await self._resolve_target_user_id()
        logger.info(
            "resolved target user target=%s target_user_id=%s",
            self.settings.target_user_id,
            self.target_user_id,
        )
        logger.info("listening source chat=%s", self.settings.source_chat)

        self.client.add_event_handler(
            self._handle_new_message,
            events.NewMessage(chats=self.source_entity),
        )
        try:
            await self.client.run_until_disconnected()
        finally:
            if self.notifier_client is not None:
                await self.notifier_client.disconnect()

    async def _start_notifier_client(self) -> None:
        if self.settings.notifier_bot_token:
            self.notifier_client = TelegramClient(
                self.settings.notifier_session_name,
                self.settings.telegram_api_id,
                self.settings.telegram_api_hash,
            )
            await self.notifier_client.start(bot_token=self.settings.notifier_bot_token)
            bot = await self.notifier_client.get_me()
            self.destination_entity = _entity_ref(self.settings.destination_channel)
            logger.info(
                "notifier bot connected bot_id=%s destination=%s",
                getattr(bot, "id", None),
                self.settings.destination_channel,
            )
            return

        self.destination_entity = await self.client.get_entity(
            _entity_ref(self.settings.destination_channel)
        )
        logger.info("using monitor user client for notifications")

    def _notification_client(self) -> TelegramClient:
        return self.notifier_client or self.client

    async def _resolve_target_user_id(self) -> int:
        target = self.settings.target_user_id.strip()
        if target.isdigit():
            return int(target)

        entity = await self.client.get_entity(target)
        entity_id = getattr(entity, "id", None)
        if entity_id is None:
            raise ValueError(f"Could not resolve TARGET_USER_ID={target} to a Telegram user id")
        return int(entity_id)

    async def _handle_new_message(self, event: events.NewMessage.Event) -> None:
        message = event.message
        try:
            sender_id = getattr(message, "sender_id", None)
            if int(sender_id or 0) != self.target_user_id:
                return

            source_chat_id = str(event.chat_id or getattr(self.source_entity, "id", "unknown"))
            logger.info(
                "found target message chat=%s message_id=%s",
                source_chat_id,
                message.id,
            )

            target = await self._stored_message_from_telethon(
                message=message,
                source_chat_id=source_chat_id,
                original_message_id=None,
            )
            self.storage.save_message(target)

            original: StoredMessage | None = None
            reply_context_unavailable = False
            if message.reply_to_msg_id:
                original = await self._get_reply_context(message, source_chat_id)
                reply_context_unavailable = original is None
                if original is not None:
                    target = replace(target, original_message_id=original.telegram_message_id)
                    self.storage.save_message(target)

            if self.storage.notification_exists(
                source_chat_id,
                message.id,
                self.settings.destination_channel,
            ):
                logger.info(
                    "notification already sent chat=%s message_id=%s",
                    source_chat_id,
                    message.id,
                )
                return

            context = NotificationContext(
                target=target,
                original=original,
                reply_context_unavailable=reply_context_unavailable,
            )
            await self.send_notification_with_optional_media(message, context)
            self.storage.save_notification(
                source_chat_id,
                message.id,
                self.settings.destination_channel,
            )
            logger.info(
                "notification sent chat=%s message_id=%s destination=%s",
                source_chat_id,
                message.id,
                self.settings.destination_channel,
            )
        except RPCError:
            logger.exception("Telegram API error while handling message_id=%s", message.id)
        except Exception:
            logger.exception("unexpected error while handling message_id=%s", message.id)

    async def _get_reply_context(self, message: Any, source_chat_id: str) -> StoredMessage | None:
        try:
            original_message = await message.get_reply_message()
            if original_message is None:
                logger.warning(
                    "reply context unavailable chat=%s message_id=%s reply_to=%s",
                    source_chat_id,
                    message.id,
                    message.reply_to_msg_id,
                )
                return None

            original = await self._stored_message_from_telethon(
                message=original_message,
                source_chat_id=source_chat_id,
                original_message_id=None,
            )
            self.storage.save_message(original)
            logger.info(
                "found reply context chat=%s target_message_id=%s original_message_id=%s",
                source_chat_id,
                message.id,
                original_message.id,
            )
            return original
        except Exception:
            logger.exception(
                "failed to fetch reply context chat=%s message_id=%s reply_to=%s",
                source_chat_id,
                message.id,
                message.reply_to_msg_id,
            )
            return None

    async def _stored_message_from_telethon(
        self,
        message: Any,
        source_chat_id: str,
        original_message_id: int | None,
    ) -> StoredMessage:
        sender = await _safe_get_sender(message)
        sender_name = _sender_name(sender)
        media_type = detect_media_type(message)
        text = extract_message_text(message)
        if not text and media_type:
            text = f"[media message: {media_type}]"

        return StoredMessage(
            source_chat_id=source_chat_id,
            telegram_message_id=message.id,
            sender_id=str(getattr(message, "sender_id", "")) or None,
            sender_name=sender_name,
            message_text=text,
            reply_to_message_id=getattr(message, "reply_to_msg_id", None),
            original_message_id=original_message_id,
            media_present=media_type is not None,
            media_type=media_type,
            message_date=getattr(message, "date", None),
            message_link=build_message_link(self.source_entity, message.id),
        )

    async def send_notification_with_optional_media(
        self,
        message: Any,
        context: NotificationContext,
    ) -> None:
        media_type = context.target.media_type
        full_text = format_notification(context, self.settings.max_text_message_length)

        if not media_type:
            await self._notification_client().send_message(self.destination_entity, full_text)
            return

        if media_type not in SUPPORTED_DOWNLOAD_MEDIA:
            text_context = NotificationContext(
                target=context.target,
                original=context.original,
                reply_context_unavailable=context.reply_context_unavailable,
                media_note=f"[media message: {media_type}]",
            )
            await self._notification_client().send_message(
                self.destination_entity,
                format_notification(text_context, self.settings.max_text_message_length),
            )
            return

        if not self.settings.download_media:
            text_context = NotificationContext(
                target=context.target,
                original=context.original,
                reply_context_unavailable=context.reply_context_unavailable,
                media_note=f"[media unavailable: {media_type}]",
            )
            await self._notification_client().send_message(
                self.destination_entity,
                format_notification(text_context, self.settings.max_text_message_length),
            )
            return

        media_path = await self.download_media_if_needed(message)
        if media_path is None:
            text_context = NotificationContext(
                target=context.target,
                original=context.original,
                reply_context_unavailable=context.reply_context_unavailable,
                media_note=f"[media unavailable: {media_type}]",
            )
            await self._notification_client().send_message(
                self.destination_entity,
                format_notification(text_context, self.settings.max_text_message_length),
            )
            return

        try:
            if len(full_text) <= self.settings.max_caption_length:
                await self._notification_client().send_file(
                    self.destination_entity,
                    media_path,
                    caption=full_text,
                )
            else:
                await self._notification_client().send_file(
                    self.destination_entity,
                    media_path,
                    caption=short_media_caption(context, self.settings.max_caption_length),
                )
                await self._notification_client().send_message(self.destination_entity, full_text)
        except Exception:
            logger.exception("failed to send media notification message_id=%s", message.id)
            fallback_context = NotificationContext(
                target=context.target,
                original=context.original,
                reply_context_unavailable=context.reply_context_unavailable,
                media_note=f"[media unavailable: {media_type}]",
            )
            await self._notification_client().send_message(
                self.destination_entity,
                format_notification(fallback_context, self.settings.max_text_message_length),
            )
        finally:
            try:
                Path(media_path).unlink(missing_ok=True)
            except OSError:
                logger.exception("failed to remove temporary media file=%s", media_path)

    async def download_media_if_needed(self, message: Any) -> str | None:
        media_type = detect_media_type(message)
        if media_type not in SUPPORTED_DOWNLOAD_MEDIA:
            return None

        file_size = getattr(getattr(message, "file", None), "size", None)
        max_bytes = self.settings.media_max_mb * 1024 * 1024
        if file_size is not None and file_size > max_bytes:
            logger.warning(
                "media is too large, skipping download message_id=%s media_type=%s size=%s limit=%s",
                message.id,
                media_type,
                file_size,
                max_bytes,
            )
            return None

        try:
            self.settings.media_temp_dir.mkdir(parents=True, exist_ok=True)
            path = await message.download_media(file=self.settings.media_temp_dir)
            return str(path) if path else None
        except Exception:
            logger.exception(
                "failed to download media message_id=%s media_type=%s",
                message.id,
                media_type,
            )
            return None


def detect_media_type(message: Any) -> str | None:
    if not getattr(message, "media", None):
        return None
    if getattr(message, "photo", None):
        return "photo"
    if getattr(message, "video", None):
        return "video"
    if getattr(message, "audio", None):
        return "audio"
    if getattr(message, "voice", None):
        return "voice"
    if getattr(message, "sticker", None):
        return "sticker"
    if getattr(message, "gif", None):
        return "animation/gif"
    if getattr(message, "document", None):
        return "document"
    return "unknown"


def extract_message_text(message: Any) -> str:
    text = getattr(message, "message", None) or getattr(message, "raw_text", None) or ""
    return str(text).strip()


def _entity_ref(value: str) -> str | int:
    stripped = value.strip()
    if stripped.lstrip("-").isdigit():
        return int(stripped)
    return stripped


def build_message_link(chat_entity: Any, message_id: int) -> str:
    username = getattr(chat_entity, "username", None)
    if username:
        return f"https://t.me/{username}/{message_id}"

    chat_id = getattr(chat_entity, "id", None)
    if chat_id is None:
        return "Link unavailable"

    internal_id = str(chat_id)
    if internal_id.startswith("-100"):
        internal_id = internal_id[4:]
    elif internal_id.startswith("-"):
        internal_id = internal_id[1:]
    return f"https://t.me/c/{internal_id}/{message_id}"


async def _safe_get_sender(message: Any) -> Any | None:
    try:
        return await message.get_sender()
    except Exception:
        logger.exception("failed to fetch sender for message_id=%s", getattr(message, "id", None))
        return None


def _sender_name(sender: Any | None) -> str | None:
    if sender is None:
        return None

    title = getattr(sender, "title", None)
    if title:
        return str(title)

    first_name = getattr(sender, "first_name", None) or ""
    last_name = getattr(sender, "last_name", None) or ""
    full_name = f"{first_name} {last_name}".strip()
    if full_name:
        return full_name

    username = getattr(sender, "username", None)
    if username:
        return f"@{username}"

    sender_id = getattr(sender, "id", None)
    return str(sender_id) if sender_id is not None else None
