from pathlib import Path

from loguru import logger

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "log"
LOG_FILE_PATH = LOG_DIR / "app.log"

LOG_DIR.mkdir(exist_ok=True)

logger.add(
    LOG_FILE_PATH,
    level="INFO",
    encoding="utf-8",
    enqueue=True,
)
