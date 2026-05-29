from __future__ import annotations

import asyncio
import logging
import signal

from app.config import load_settings
from app.storage import create_storage
from app.telegram_client import TelegramTargetMonitor


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


async def async_main() -> None:
    settings = load_settings()
    configure_logging(settings.log_level)

    storage = create_storage(settings.database_url)
    monitor = TelegramTargetMonitor(settings=settings, storage=storage)

    try:
        await monitor.run()
    finally:
        storage.close()


def main() -> None:
    try:
        asyncio.run(async_main())
    except (KeyboardInterrupt, asyncio.CancelledError):
        logging.getLogger(__name__).info("service stopped")


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal.default_int_handler)
    main()

