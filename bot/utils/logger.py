import logging
import os
from pathlib import Path


DEFAULT_LOG_FILE = Path(__file__).resolve().parents[2] / "logs" / "adoption_bot.log"


def configure_logging(level: str = "INFO", *, log_file: str | os.PathLike[str] | None = None) -> None:
    log_level = getattr(logging, level.upper(), logging.INFO)
    log_path = Path(log_file) if log_file else DEFAULT_LOG_FILE

    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(log_level)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    root_logger.addHandler(stream_handler)

    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
    except OSError as exc:
        root_logger.warning("File logging disabled; unable to open log file '%s': %s", log_path, exc)
        return

    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)
