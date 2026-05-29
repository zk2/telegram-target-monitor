from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(name: str, default: int | None = None) -> int:
    value = os.getenv(name)
    if value is None or value == "":
        if default is None:
            raise ValueError(f"{name} is required")
        return default
    return int(value)


def _as_str(name: str, default: str | None = None) -> str:
    value = os.getenv(name)
    if value is None or value == "":
        if default is None:
            raise ValueError(f"{name} is required")
        return default
    return value


@dataclass(frozen=True)
class Settings:
    telegram_api_id: int
    telegram_api_hash: str
    telegram_session_name: str
    source_chat: str
    target_user_id: str
    destination_channel: str
    database_url: str
    log_level: str
    download_media: bool
    media_temp_dir: Path
    media_max_mb: int
    max_text_message_length: int
    max_caption_length: int
    notifier_bot_token: str | None
    notifier_session_name: str


def load_settings(env_file: str | Path = ".env") -> Settings:
    load_dotenv(env_file)

    return Settings(
        telegram_api_id=_as_int("TELEGRAM_API_ID"),
        telegram_api_hash=_as_str("TELEGRAM_API_HASH"),
        telegram_session_name=_as_str("TELEGRAM_SESSION_NAME", "telegram-target-monitor"),
        source_chat=_as_str("SOURCE_CHAT"),
        target_user_id=_as_str("TARGET_USER_ID"),
        destination_channel=_as_str("DESTINATION_CHANNEL"),
        database_url=_as_str("DATABASE_URL", "sqlite:///data/messages.db"),
        log_level=_as_str("LOG_LEVEL", "INFO").upper(),
        download_media=_as_bool(os.getenv("DOWNLOAD_MEDIA"), True),
        media_temp_dir=Path(_as_str("MEDIA_TEMP_DIR", "/tmp/telegram-target-monitor")),
        media_max_mb=_as_int("MEDIA_MAX_MB", 50),
        max_text_message_length=_as_int("MAX_TEXT_MESSAGE_LENGTH", 3000),
        max_caption_length=_as_int("MAX_CAPTION_LENGTH", 1000),
        notifier_bot_token=os.getenv("NOTIFIER_BOT_TOKEN") or None,
        notifier_session_name=_as_str("NOTIFIER_SESSION_NAME", "sessions/telegram-target-monitor-notifier"),
    )

