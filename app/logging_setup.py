import json
import logging
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.config import get_settings

_logger: logging.Logger | None = None


def _get_logger() -> logging.Logger:
    global _logger
    if _logger is not None:
        return _logger
    log_dir = Path(get_settings().log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("rag.events")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in logger.handlers[:]:  # avoid duplicate handlers if this runs twice
        handler.close()
        logger.removeHandler(handler)

    # Rotating file: at most 4 files of about 5 MB each
    file_handler = RotatingFileHandler(
        log_dir / "app.jsonl", maxBytes=5_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(logging.Formatter("%(message)s"))
    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(file_handler)
    logger.addHandler(console)
    _logger = logger
    return logger


def question_for_log(question: str) -> str:
    if get_settings().log_questions:
        return question
    return f"<hidden: {len(question)} characters>"


def log_event(event: str, **fields) -> None:
    """Write one JSON object per line, so logs are easy to search and summarise."""
    record = {
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "event": event,
        **fields,
    }
    _get_logger().info(json.dumps(record, ensure_ascii=False, default=str))