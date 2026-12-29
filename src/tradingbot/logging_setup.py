"""Set up log messages for the terminal and for one file per UTC day."""

import logging
import time
from pathlib import Path

LOGGER_NAME = "tradingbot"
LINE_FORMAT = "%(asctime)s UTC | %(levelname)s | %(name)s | %(message)s"
DAY_FORMAT = "%Y-%m-%d"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


class DailyFileHandler(logging.FileHandler):
    """Write messages to one file per UTC day."""

    def __init__(self, log_folder: Path) -> None:
        """Create the folder if needed and choose the file for today."""
        log_folder.mkdir(parents=True, exist_ok=True)
        self.log_folder = log_folder
        self.current_day = get_utc_day(time.time())
        # With delay, the file is only created when the first message is written.
        super().__init__(self.get_log_path(), mode="a", encoding="utf-8", delay=True)

    def get_log_path(self) -> Path:
        """Return the path of the log file for the current day."""
        return self.log_folder / f"{self.current_day}.log"

    def change_day(self, new_day: str) -> None:
        """Close the old file and choose the file for the new day."""
        if self.stream is not None:
            self.stream.close()
            # FileHandler opens baseFilename again when there is no open stream.
            self.stream = None
        self.current_day = new_day
        self.baseFilename = str(self.get_log_path().absolute())

    def emit(self, record: logging.LogRecord) -> None:
        """Write one message to the file of its UTC day."""
        message_day = get_utc_day(record.created)
        try:
            if message_day != self.current_day:
                self.change_day(message_day)
            super().emit(record)
        except OSError:
            # A log file that cannot be opened must not stop the bot.
            self.handleError(record)


def get_utc_day(timestamp: float) -> str:
    """Return the UTC date of a timestamp, such as 2026-12-29."""
    return time.strftime(DAY_FORMAT, time.gmtime(timestamp))


def create_formatter() -> logging.Formatter:
    """Create the line format, with the time in UTC."""
    formatter = logging.Formatter(LINE_FORMAT, datefmt=TIME_FORMAT)
    # The default converter uses the local time of the computer.
    formatter.converter = time.gmtime
    return formatter


def remove_handlers(logger: logging.Logger) -> None:
    """Remove and close all handlers of a logger."""
    # The loop uses a copy, because removing changes the original list.
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()


def setup_logging(log_folder: Path) -> None:
    """Send messages from INFO and above to the terminal and to the daily file."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    # Without this, a second call would write every message twice.
    remove_handlers(logger)
    formatter = create_formatter()
    for handler in [logging.StreamHandler(), DailyFileHandler(log_folder)]:
        handler.setFormatter(formatter)
        logger.addHandler(handler)
