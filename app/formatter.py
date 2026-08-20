from __future__ import annotations

from datetime import datetime

from app.models import NotificationContext, StoredMessage


def format_notification(context: NotificationContext, max_length: int) -> str:
    target = context.target
    parts: list[str] = []

    # The reply context goes first so the digest reads in conversation order:
    # what was asked, then what the target user answered.
    if context.original:
        original = context.original
        parts.extend(
            [
                "↩️ Reply to",
                "",
                f"👤 {original.sender_name or original.sender_id or 'Unknown'}",
                f"🕒 {_format_dt(original.message_date)}",
                f"💬 {_clean_text(original.message_text)}",
                "",
            ]
        )
    elif context.reply_context_unavailable:
        parts.extend(["↩️ Reply to", "", "Reply context unavailable", ""])

    parts.extend(
        [
            "👤 Target message",
            "",
            f"🕒 {_format_dt(target.message_date)}",
            f"👤 {target.sender_name or target.sender_id or 'Unknown'}",
            f"💬 {_clean_text(target.message_text)}",
        ]
    )

    if context.media_note:
        parts.extend(["", context.media_note])

    parts.extend(["", f"🔗 {target.message_link or 'Link unavailable'}"])

    return truncate_text("\n".join(parts), max_length)


def short_media_caption(context: NotificationContext, max_length: int) -> str:
    target = context.target
    text = "\n".join(
        [
            "👤 Target message",
            f"🕒 {_format_dt(target.message_date)}",
            f"👤 {target.sender_name or target.sender_id or 'Unknown'}",
            f"🔗 {target.message_link or 'Link unavailable'}",
        ]
    )
    return truncate_text(text, max_length)


def truncate_text(text: str, max_length: int) -> str:
    if max_length <= 0 or len(text) <= max_length:
        return text
    suffix = "\n...[truncated]"
    return text[: max_length - len(suffix)].rstrip() + suffix


def _format_dt(value: datetime | None) -> str:
    if value is None:
        return "unknown"
    return value.strftime("%Y-%m-%d %H:%M")


def _clean_text(text: str | None) -> str:
    value = (text or "").strip()
    return value or "[no text]"

