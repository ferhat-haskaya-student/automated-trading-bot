"""Tests for the feed that reads saved bars."""

import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from tradingbot.feeds.history import HistoryFeed
from tradingbot.models import Bar, Instrument
from tradingbot.storage import StorageError, save_bars

BITCOIN = Instrument("BTC/USD", "alpaca", Decimal("0.001"), Decimal("0.000000001"))
ONE_MINUTE = timedelta(minutes=1)
BAR_TIMES = [
    datetime(2025, 11, 1, 23, 59, tzinfo=UTC),
    datetime(2025, 11, 2, 0, 0, tzinfo=UTC),
    datetime(2025, 11, 3, 23, 59, tzinfo=UTC),
    datetime(2025, 11, 4, 0, 0, tzinfo=UTC),
    datetime(2025, 11, 8, 12, 0, tzinfo=UTC),
]


@pytest.fixture
def price_path(tmp_path: Path) -> Path:
    """Save one bar for each time and return the path of the file."""
    path = tmp_path / "bars.parquet"
    bars = [Bar("BTC/USD", time, 10, 10, 10, 10, Decimal(1)) for time in BAR_TIMES]
    save_bars(path, BITCOIN, "1Min", bars)
    return path


def test_start_is_included_and_end_is_not(price_path: Path) -> None:
    """Check the bars directly before and after midnight on both dates."""
    feed = HistoryFeed(price_path, date(2025, 11, 2), date(2025, 11, 4), ONE_MINUTE)
    assert [bar.time for bar in feed.bars()] == BAR_TIMES[1:3]
    # A second call begins again with the first bar.
    assert len(list(feed.bars())) == 2


def test_longer_bars_are_built_inside_the_dates(price_path: Path) -> None:
    """Check that bars of one hour contain no minute from outside the dates."""
    feed = HistoryFeed(price_path, date(2025, 11, 2), date(2025, 11, 4), timedelta(hours=1))
    bars = list(feed.bars())
    assert [bar.time for bar in bars] == [
        datetime(2025, 11, 2, 0, tzinfo=UTC),
        datetime(2025, 11, 3, 23, tzinfo=UTC),
    ]
    assert [bar.volume for bar in bars] == [1, 1]


def test_instrument_comes_from_the_file(price_path: Path) -> None:
    """Check the details of the coin."""
    feed = HistoryFeed(price_path, date(2025, 11, 1), date(2025, 11, 9), ONE_MINUTE)
    assert feed.instrument == BITCOIN


# The dates are before all bars, in a gap between two bars, and after all bars.
@pytest.mark.parametrize(
    ("start", "end"),
    [
        (date(2025, 10, 1), date(2025, 11, 1)),
        (date(2025, 11, 5), date(2025, 11, 8)),
        (date(2025, 11, 9), date(2025, 11, 20)),
    ],
)
def test_no_bars_inside_the_dates_gives_error(price_path: Path, start: date, end: date) -> None:
    """Check that the error says how to get the prices."""
    with pytest.raises(StorageError, match="tradingbot download"):
        HistoryFeed(price_path, start, end, ONE_MINUTE)


@pytest.mark.parametrize(
    ("start", "end", "wanted_dates"),
    [
        (date(2025, 10, 31), date(2025, 11, 9), "from 2025-10-31 to 2025-11-08"),
        (date(2025, 11, 1), date(2025, 11, 10), "from 2025-11-01 to 2025-11-09"),
        (date(2025, 10, 31), date(2025, 11, 10), "from 2025-10-31 to 2025-11-09"),
    ],
)
def test_missing_days_give_one_warning(
    price_path: Path, caplog: pytest.LogCaptureFixture, start: date, end: date, wanted_dates: str
) -> None:
    """Check the warning when the start, the end, or both are missing."""
    HistoryFeed(price_path, start, end, ONE_MINUTE)
    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.WARNING
    assert "from 2025-11-01 to 2025-11-08" in caplog.messages[0]
    assert wanted_dates in caplog.messages[0]


def test_complete_dates_give_no_warning(price_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Check that bars on the first and the last day are enough."""
    HistoryFeed(price_path, date(2025, 11, 1), date(2025, 11, 9), ONE_MINUTE)
    assert caplog.records == []
