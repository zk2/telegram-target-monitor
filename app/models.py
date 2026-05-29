from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class StoredMessage:
    source_chat_id: str
    telegram_message_id: int
    sender_id: str | None
    sender_name: str | None
    message_text: str | None
    reply_to_message_id: int | None
    original_message_id: int | None
    media_present: bool
    media_type: str | None
    message_date: datetime | None
    message_link: str | None


@dataclass(frozen=True)
class NotificationContext:
    target: StoredMessage
    original: StoredMessage | None = None
    reply_context_unavailable: bool = False
    media_note: str | None = None

