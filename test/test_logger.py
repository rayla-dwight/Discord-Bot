import logging
from pathlib import Path

from bot.utils.logger import DEFAULT_LOG_FILE, configure_logging


def _file_handlers() -> list[logging.FileHandler]:
    return [handler for handler in logging.getLogger().handlers if isinstance(handler, logging.FileHandler)]


def test_default_log_path_is_repo_relative() -> None:
    expected = Path(__file__).resolve().parents[1] / "logs" / "adoption_bot.log"
    assert DEFAULT_LOG_FILE == expected


def test_configure_logging_uses_default_file_path() -> None:
    configure_logging("INFO")
    file_handlers = _file_handlers()

    try:
        assert file_handlers
        assert Path(file_handlers[0].baseFilename) == DEFAULT_LOG_FILE
    finally:
        logging.getLogger().handlers.clear()


def test_configure_logging_gracefully_handles_unwritable_file(monkeypatch, capsys) -> None:
    def raise_os_error(*_args, **_kwargs):
        raise OSError("boom")

    monkeypatch.setattr(logging, "FileHandler", raise_os_error)

    configure_logging("INFO", log_file="/definitely/not/writable/adoption_bot.log")
    captured = capsys.readouterr()

    try:
        assert len(logging.getLogger().handlers) == 1
        assert "File logging disabled; unable to open log file" in captured.err
    finally:
        logging.getLogger().handlers.clear()
