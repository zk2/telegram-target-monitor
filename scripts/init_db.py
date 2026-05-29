from __future__ import annotations

import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import load_settings
from app.storage import create_storage


def main() -> None:
    settings = load_settings(PROJECT_ROOT / ".env")
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )

    storage = create_storage(settings.database_url)
    try:
        storage.init_db()
        logging.getLogger(__name__).info("database initialized")
    finally:
        storage.close()


if __name__ == "__main__":
    main()

