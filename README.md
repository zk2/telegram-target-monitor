# telegram-target-monitor

A small Python service built with Telethon. It listens to one Telegram chat as a user client and sends a digest to your private Telegram channel for messages from one target user. When the target user replies to another message, the service also saves and includes that reply context.

## Project Structure

```text
telegram-target-monitor/
  app/
    __init__.py
    main.py
    config.py
    telegram_client.py
    storage.py
    formatter.py
    models.py
  scripts/
    init_db.py
  systemd/
    telegram-target-monitor.service
  data/
  .env.example
  requirements.txt
  README.md
```

## Architecture

`app/main.py` loads configuration, configures logging, creates the storage backend, and starts the Telethon service.

`app/telegram_client.py` contains the main runtime flow: it listens for new messages, filters by `TARGET_USER_ID`, loads reply context when available, stores messages, prevents duplicate notifications through the `notifications` table, and sends either text or media notifications.

`app/storage.py` defines the `Storage` interface and the current `SQLiteStorage` implementation. The Telegram business logic depends on the interface, so a Postgres implementation can be added later without rewriting the message handler.

`app/formatter.py` is responsible for notification text formatting and truncation according to Telegram limits.

## Configuration

Copy the example environment file:

```bash
cp .env.example .env
```

Example `.env`:

```env
TELEGRAM_API_ID=123456
TELEGRAM_API_HASH=0123456789abcdef0123456789abcdef
TELEGRAM_SESSION_NAME=sessions/telegram-target-monitor
SOURCE_CHAT=@source_chat_username
TARGET_USER_ID=@target_user
DESTINATION_CHANNEL=@my_private_digest_channel
NOTIFIER_BOT_TOKEN=
NOTIFIER_SESSION_NAME=sessions/telegram-target-monitor-notifier
DATABASE_URL=sqlite:///data/messages.db
LOG_LEVEL=INFO

DOWNLOAD_MEDIA=true
MEDIA_TEMP_DIR=/tmp/telegram-target-monitor
MEDIA_MAX_MB=50
MAX_TEXT_MESSAGE_LENGTH=3000
MAX_CAPTION_LENGTH=1000
```

`SOURCE_CHAT` can be a username, invite link, numeric chat id, or any Telethon entity string. `TARGET_USER_ID` can be either a numeric Telegram user id or a public username like `@target_user`. Username resolution happens once at startup, so the username must be public or otherwise resolvable by the logged-in Telegram account. `DESTINATION_CHANNEL` can be a username or private channel id that your Telegram user account can access.

`NOTIFIER_BOT_TOKEN` is optional. Leave it empty to send notifications from the same user client. Set it to the token of your existing notification bot, for example `@zk_cr_bot`, if you want unread push notifications in your own Telegram account; Telegram marks messages sent by your own user account as already read. For direct bot-to-you notifications, set `DESTINATION_CHANNEL` to your numeric Telegram user id and make sure you have started the bot with `/start`. For channel notifications, set `DESTINATION_CHANNEL` to that channel and add the bot as an admin with permission to post messages.

## Server Installation

```bash
sudo yum check-update || true
sudo yum install -y python3.11 python3.11-pip
sudo mkdir -p /opt/apps/telegram-target-monitor
sudo chown "$USER":"$USER" /opt/apps/telegram-target-monitor
```

Copy the project to `/opt/apps/telegram-target-monitor`, then run:

```bash
cd /opt/apps/telegram-target-monitor
python3.11 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
mkdir -p data sessions
cp .env.example .env
```

Fill `.env` with real values before starting the service.

## Database Initialization

The service creates SQLite tables automatically at startup. You can also initialize them manually:

```bash
source .venv/bin/activate
python scripts/init_db.py
```

## First Telegram Session Login

Telethon runs as a user client, so the first launch must be interactive:

```bash
cd /opt/apps/telegram-target-monitor
source .venv/bin/activate
python -m app.main
```

Enter your phone number, the Telegram login code, and your 2FA password if enabled. After the client connects successfully, stop it with `Ctrl+C`. The session file will be created from `TELEGRAM_SESSION_NAME`, for example `sessions/telegram-target-monitor.session`.

## Manual Run

```bash
cd /opt/apps/telegram-target-monitor
source .venv/bin/activate
python -m app.main
```

The service does not read the full chat history on startup. It only listens for new messages received after the service starts.

## systemd Service Installation

Create a dedicated system user and grant ownership of the project directory:

```bash
sudo useradd --system --home /opt/apps/telegram-target-monitor --shell /usr/sbin/nologin telegram-monitor
sudo chown -R telegram-monitor:telegram-monitor /opt/apps/telegram-target-monitor
```

Install the unit file:

```bash
sudo cp /opt/apps/telegram-target-monitor/systemd/telegram-target-monitor.service /etc/systemd/system/telegram-target-monitor.service
sudo systemctl daemon-reload
sudo systemctl enable telegram-target-monitor
sudo systemctl start telegram-target-monitor
```

Check service status:

```bash
sudo systemctl status telegram-target-monitor
```

View logs:

```bash
sudo journalctl -u telegram-target-monitor -f
sudo journalctl -u telegram-target-monitor --since "1 hour ago"
```

## Media Messages

For `photo`, `video`, and `audio`, the service downloads the file to a temporary directory and sends it to the destination channel with `send_file`. The temporary file is deleted after successful delivery or fallback handling.

If a file is larger than `MEDIA_MAX_MB`, it is not downloaded. The service sends a text notification with the message link and a media-unavailable note. Unsupported media types such as sticker, voice, document, or GIF do not break processing; they are sent as text notifications with a media note.

## Notification Format

```text
↩️ Reply to

👤 OriginalAuthor
🕒 2026-05-29 14:32
💬 <original text>

👤 Target message

🕒 2026-05-29 14:35
👤 TargetUser
💬 <text>

🔗 <link>
```

The reply context comes first so the notification reads in conversation order: the message being answered, then the target user's answer. The reply block is omitted entirely when the target message is not a reply.

If reply context cannot be fetched, the notification includes `Reply context unavailable`.

## SQLite Schema

`messages`:

```sql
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
);
```

`notifications`:

```sql
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_chat_id TEXT NOT NULL,
    telegram_message_id INTEGER NOT NULL,
    destination_channel TEXT NOT NULL,
    sent_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_chat_id, telegram_message_id, destination_channel)
);
```
