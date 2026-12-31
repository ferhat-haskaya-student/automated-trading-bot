"""A price feed that reads saved bars from a file."""

import logging
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from tradingbot.config import BAR_LENGTHS, SAVED_BAR_SIZE
from tradingbot.feeds.bar_builder import build_longer_bars
from tradingbot.models import Bar
from tradingbot.storage import StorageError, read_bars, read_instrument, read_time_range

logger = logging.getLogger(__name__)


class HistoryFeed:
    """Give the bars between two dates, in the size that the strategy trades on."""

    def __init__(self, path: Path, start: date, end: date, bar_length: timedelta) -> None:
        """Remember the dates and check that the file has bars for them."""
        self.path = path
        self.start = start
        self.end = end
        self.bar_length = bar_length
        # Each day begins at midnight in UTC.
        self.start_time = datetime.combine(start, time.min, tzinfo=UTC)
        self.end_time = datetime.combine(end, time.min, tzinfo=UTC)
        self.instrument = read_instrument(path)
        self.check_has_bars()
        self.warn_about_missing_days()

    def bars(self) -> Iterator[Bar]:
        """Give the saved bars, or longer bars that are built from them."""
        if self.bar_length == BAR_LENGTHS[SAVED_BAR_SIZE]:
            return self.saved_bars()
        # The dates begin and end at midnight, so they never cut a longer bar into two parts.
        return build_longer_bars(self.saved_bars(), self.bar_length)

    def saved_bars(self) -> Iterator[Bar]:
        """Give the saved bars from the start date up to the end date, which is not included."""
        for bar in read_bars(self.path):
            # The bars are sorted by time, so no later bar can be inside the dates.
            if bar.time >= self.end_time:
                return
            if bar.time >= self.start_time:
                yield bar

    def check_has_bars(self) -> None:
        """Raise StorageError if no saved bar is inside the dates."""
        first_bar = next(self.saved_bars(), None)
        if first_bar is None:
            raise StorageError(
                f"{self.path} has no bars from {self.start} to {self.end} (not included). "
                'Run "tradingbot download" first'
            )

    def warn_about_missing_days(self) -> None:
        """Log a warning if the saved bars start too late or end too early."""
        first_time, last_time = read_time_range(self.path)
        first_saved_day = first_time.date()
        last_saved_day = last_time.date()
        last_wanted_day = self.end - timedelta(days=1)
        if first_saved_day > self.start or last_saved_day < last_wanted_day:
            logger.warning(
                "The saved bars go from %s to %s, but the wanted dates go from %s to %s",
                first_saved_day,
                last_saved_day,
                self.start,
                last_wanted_day,
            )
