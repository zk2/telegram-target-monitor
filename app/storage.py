from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Protocol
from urllib.parse import unquote

from app.models import StoredMessage

logger = logging.getLogger(__name__)


class Storage(Protocol):
    def init_db(self) -> None: ...

    def save_message(self, message: StoredMessage) -> None: ...

    def notification_exists(
        self,
        source_chat_id: str,
        telegram_message_id: int,
        destination_channel: str,
    ) -> bool: ...

    def save_notification(
        self,
        source_chat_id: str,
        telegram_message_id: int,
        destination_channel: str,
    ) -> None: ...

    def close(self) -> None: ...


class SQLiteStorage:
    def __init__(self, database_url: str) -> None:
        self.database_path = _sqlite_path_from_url(database_url)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.database_path)
        self.connection.row_factory = sqlite3.Row

    def init_db(self) -> None:
        logger.info("initializing SQLite database at %s", self.database_path)
        with self.connection:
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_chat_id TEXT NOT NULL,
                    telegram_message_id INTEGER NOT NULL,
                    sender_id TEXT,
                    sender_name TEXT,
                    message_text TEXT,
                    reply_to_message_id INTEGER NULL,
                    original_message_id INTEGER NULL,
                    media_present INTEGER DEFAULT 0,
                    media_type TEXT NULL,
                    message_date TEXT,
                    message_link TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(source_chat_id, telegram_message_id)
                )
                """
            )
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_chat_id TEXT NOT NULL,
                    telegram_message_id INTEGER NOT NULL,
                    destination_channel TEXT NOT NULL,
                    sent_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(source_chat_id, telegram_message_id, destination_channel)
                )
                """
            )
            self._add_column_if_missing("messages", "media_present", "INTEGER DEFAULT 0")
            self._add_column_if_missing("messages", "media_type", "TEXT NULL")

    def save_message(self, message: StoredMessage) -> None:
        try:
            with self.connection:
                self.connection.execute(
                    """
                    INSERT INTO messages (
                        source_chat_id,
                        telegram_message_id,
                        sender_id,
                        sender_name,
                        message_text,
                        reply_to_message_id,
                        original_message_id,
                        media_present,
                        media_type,
                        message_date,
                        message_link
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(source_chat_id, telegram_message_id) DO UPDATE SET
                        sender_id = excluded.sender_id,
                        sender_name = excluded.sender_name,
                        message_text = excluded.message_text,
                        reply_to_message_id = excluded.reply_to_message_id,
                        original_message_id = excluded.original_message_id,
                        media_present = excluded.media_present,
                        media_type = excluded.media_type,
                        message_date = excluded.message_date,
                        message_link = excluded.message_link
                    """,
                    (
                        message.source_chat_id,
                        message.telegram_message_id,
                        message.sender_id,
                        message.sender_name,
                        message.message_text,
                        message.reply_to_message_id,
                        message.original_message_id,
                        int(message.media_present),
                        message.media_type,
                        message.message_date.isoformat() if message.message_date else None,
                        message.message_link,
                    ),
                )
        except sqlite3.Error:
            logger.exception(
                "database error while saving message chat=%s message_id=%s",
                message.source_chat_id,
                message.telegram_message_id,
            )
            raise

    def notification_exists(
        self,
        source_chat_id: str,
        telegram_message_id: int,
        destination_channel: str,
    ) -> bool:
        try:
            row = self.connection.execute(
                """
                SELECT 1
                FROM notifications
                WHERE source_chat_id = ?
                  AND telegram_message_id = ?
                  AND destination_channel = ?
                LIMIT 1
                """,
                (source_chat_id, telegram_message_id, destination_channel),
            ).fetchone()
            return row is not None
        except sqlite3.Error:
            logger.exception(
                "database error while checking notification chat=%s message_id=%s",
                source_chat_id,
                telegram_message_id,
            )
            raise

    def save_notification(
        self,
        source_chat_id: str,
        telegram_message_id: int,
        destination_channel: str,
    ) -> None:
        try:
            with self.connection:
                self.connection.execute(
                    """
                    INSERT OR IGNORE INTO notifications (
                        source_chat_id,
                        telegram_message_id,
                        destination_channel
                    )
                    VALUES (?, ?, ?)
                    """,
                    (source_chat_id, telegram_message_id, destination_channel),
                )
        except sqlite3.Error:
            logger.exception(
                "database error while saving notification chat=%s message_id=%s",
                source_chat_id,
                telegram_message_id,
            )
            raise

    def close(self) -> None:
        self.connection.close()

    def _add_column_if_missing(self, table: str, column: str, definition: str) -> None:
        columns = {
            row["name"]
            for row in self.connection.execute(f"PRAGMA table_info({table})").fetchall()
        }
        if column not in columns:
            self.connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _sqlite_path_from_url(database_url: str) -> Path:
    if database_url == "sqlite:///:memory:":
        return Path(":memory:")
    if database_url.startswith("sqlite:////"):
        return Path(unquote(database_url.removeprefix("sqlite:///")))
    if database_url.startswith("sqlite:///"):
        return Path(unquote(database_url.removeprefix("sqlite:///")))
    raise ValueError("Only sqlite:/// database URLs are supported by SQLiteStorage")


def create_storage(database_url: str) -> Storage:
    if database_url.startswith("sqlite:///"):
        return SQLiteStorage(database_url)
    raise ValueError("Only sqlite:/// is implemented. Add a Postgres Storage implementation later.")
