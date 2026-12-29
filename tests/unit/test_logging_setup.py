"""Tests for the log messages in the terminal and in the daily files."""

import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tradingbot.logging_setup import setup_logging


@pytest.fixture(autouse=True)
def clean_logger() -> Iterator[None]:
    """Close and remove the handlers after each test."""
    yield
    logger = logging.getLogger("tradingbot")
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.setLevel(logging.NOTSET)


def write_error_at(moment: datetime, message: str) -> None:
    """Log an error as if it happened at the given moment."""
    logger = logging.getLogger("tradingbot.config")
    record = logger.makeRecord(logger.name, logging.ERROR, __file__, 1, message, None, None)
    record.created = moment.timestamp()
    logger.handle(record)


def read_all_logs(log_folder: Path) -> str:
    """Return the text of all log files in a folder."""
    text = ""
    for log_path in sorted(log_folder.glob("*.log")):
        text += log_path.read_text(encoding="utf-8")
    return text


def test_error_line_has_time_level_module_and_reason(tmp_path: Path) -> None:
    """Check the complete line that is written for an error."""
    setup_logging(tmp_path)
    write_error_at(datetime(2026, 12, 29, 14, 5, 9, tzinfo=UTC), "file not found")
    expected_line = "2026-12-29 14:05:09 UTC | ERROR | tradingbot.config | file not found\n"
    assert (tmp_path / "2026-12-29.log").read_text(encoding="utf-8") == expected_line


def test_info_is_written_and_debug_is_not(tmp_path: Path) -> None:
    """Check that only messages from INFO and above are written."""
    setup_logging(tmp_path)
    logger = logging.getLogger("tradingbot.config")
    logger.info("info message")
    logger.debug("debug message")
    log_text = read_all_logs(tmp_path)
    assert "info message" in log_text
    assert "debug message" not in log_text


def test_message_appears_in_terminal(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Check that the terminal shows the same line as the file."""
    setup_logging(tmp_path)
    logging.getLogger("tradingbot.config").info("hello terminal")
    terminal_text = capsys.readouterr().err
    assert "UTC | INFO | tradingbot.config | hello terminal" in terminal_text
    assert terminal_text == read_all_logs(tmp_path)


def test_midnight_utc_starts_a_new_file(tmp_path: Path) -> None:
    """Check that messages around midnight UTC go into two files."""
    setup_logging(tmp_path)
    write_error_at(datetime(2026, 12, 29, 23, 59, 59, tzinfo=UTC), "before midnight")
    write_error_at(datetime(2026, 12, 30, 0, 0, 0, tzinfo=UTC), "after midnight")

    file_names = sorted(path.name for path in tmp_path.iterdir())
    assert file_names == ["2026-12-29.log", "2026-12-30.log"]
    first_text = (tmp_path / "2026-12-29.log").read_text(encoding="utf-8")
    second_text = (tmp_path / "2026-12-30.log").read_text(encoding="utf-8")
    assert "before midnight" in first_text and "after midnight" not in first_text
    assert "after midnight" in second_text and "before midnight" not in second_text


def test_setup_twice_writes_message_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check that a second setup does not write messages twice."""
    setup_logging(tmp_path)
    setup_logging(tmp_path)
    logging.getLogger("tradingbot.config").info("only once")
    assert read_all_logs(tmp_path).count("only once") == 1
    assert capsys.readouterr().err.count("only once") == 1


def test_other_library_is_not_written(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Check that a message from another library is not written."""
    setup_logging(tmp_path)
    logging.getLogger("other_library").error("library message")
    assert "library message" not in read_all_logs(tmp_path)
    assert "library message" not in capsys.readouterr().err


def test_missing_folder_is_created(tmp_path: Path) -> None:
    """Check that the log folder is created when it is missing."""
    log_folder = tmp_path / "new" / "logs"
    setup_logging(log_folder)
    assert log_folder.is_dir()


def test_existing_file_is_kept(tmp_path: Path) -> None:
    """Check that new messages are added after the old text, in UTF-8."""
    log_path = tmp_path / "2026-12-29.log"
    log_path.write_text("old line\n", encoding="utf-8")
    setup_logging(tmp_path)
    write_error_at(datetime(2026, 12, 29, 14, 5, 9, tzinfo=UTC), "price in zł")
    log_text = log_path.read_text(encoding="utf-8")
    assert log_text.startswith("old line\n")
    assert log_text.endswith("price in zł\n")


def test_file_problem_does_not_stop_the_program(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check that a file that cannot be opened is reported without an exception."""
    log_folder = tmp_path / "logs"
    setup_logging(log_folder)
    log_folder.rmdir()
    logging.getLogger("tradingbot.config").info("no folder")
    assert "Logging error" in capsys.readouterr().err
