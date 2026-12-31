"""Tests for building longer bars from 1-minute bars."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from tradingbot.feeds.bar_builder import build_longer_bars
from tradingbot.models import Bar

ONE_MINUTE = timedelta(minutes=1)
ONE_HOUR = timedelta(hours=1)
# The first bar starts at this time.
START = datetime(2025, 11, 1, 14, tzinfo=UTC)


def make_bar(minute: int) -> Bar:
    """Create a bar with prices that are different in every minute after the start."""
    # The prices go up and down, so the highest and the lowest one are not always at the end.
    price = 1000 + minute * 37 % 101
    return Bar(
        symbol="BTC/USD",
        time=START + minute * ONE_MINUTE,
        open=price,
        high=price + 5,
        low=price - 5,
        close=price + 1,
        volume=Decimal("0.1"),
    )


def make_bars(minutes: range) -> list[Bar]:
    """Create one bar for each minute after the start."""
    return [make_bar(minute) for minute in minutes]


def test_normal_hour_becomes_one_bar() -> None:
    """Check every value of a longer bar."""
    prices = [(10, 12, 9, 11), (11, 20, 10, 15), (15, 16, 3, 8)]
    bars = []
    for minute, (open_price, high, low, close) in enumerate(prices):
        time = START + minute * ONE_MINUTE
        bars.append(Bar("BTC/USD", time, open_price, high, low, close, Decimal("0.1")))
    assert list(build_longer_bars(bars, ONE_HOUR)) == [
        Bar("BTC/USD", START, 10, 20, 3, 8, Decimal("0.3"))
    ]


def test_full_hours_are_split_at_the_clock() -> None:
    """Check that minute 59 is in the first hour and minute 60 is in the second one."""
    longer_bars = list(build_longer_bars(make_bars(range(120)), ONE_HOUR))
    assert [bar.time for bar in longer_bars] == [START, START + ONE_HOUR]
    assert longer_bars[0].close == make_bar(59).close
    assert longer_bars[1].open == make_bar(60).open


def test_missing_first_minute_keeps_the_start_time() -> None:
    """Check that the bar still starts at 14:00 when the first saved minute is 14:02."""
    longer_bars = list(build_longer_bars(make_bars(range(2, 60)), ONE_HOUR))
    assert [bar.time for bar in longer_bars] == [START]
    assert longer_bars[0].open == make_bar(2).open


def test_missing_hour_gives_no_bar() -> None:
    """Check that an hour without any minute is left out."""
    bars = make_bars(range(60)) + make_bars(range(120, 180))
    longer_bars = list(build_longer_bars(bars, ONE_HOUR))
    assert [bar.time for bar in longer_bars] == [START, START + 2 * ONE_HOUR]


@pytest.mark.parametrize("bar_length", [ONE_HOUR, 2 * ONE_HOUR, timedelta(days=1)])
def test_new_day_starts_a_new_bar(bar_length: timedelta) -> None:
    """Check that 23:59 and 00:00 are never in the same bar."""
    # The start is at 14:00, so midnight is 600 minutes later.
    longer_bars = list(build_longer_bars(make_bars(range(599, 601)), bar_length))
    midnight = datetime(2025, 11, 2, tzinfo=UTC)
    assert [bar.time for bar in longer_bars] == [midnight - bar_length, midnight]


def test_last_group_can_be_incomplete() -> None:
    """Check that the last bar contains the minutes that exist."""
    longer_bars = list(build_longer_bars(make_bars(range(70)), ONE_HOUR))
    assert len(longer_bars) == 2
    assert longer_bars[1].close == make_bar(69).close
    assert longer_bars[1].volume == 1


def test_one_minute_bars_stay_unchanged() -> None:
    """Check that groups of one minute give the same bars."""
    bars = make_bars(range(10))
    assert list(build_longer_bars(bars, ONE_MINUTE)) == bars


def test_no_bars_give_no_longer_bar() -> None:
    """Check an empty input."""
    assert list(build_longer_bars([], ONE_HOUR)) == []


@pytest.mark.parametrize("minutes", [5, 15, 60, 120, 1440])
def test_longer_bar_never_contains_a_minute_after_its_end(minutes: int) -> None:
    """Check that every value comes only from the minutes between the start and the end."""
    bar_length = minutes * ONE_MINUTE
    bars = make_bars(range(3000))
    for longer_bar in build_longer_bars(bars, bar_length):
        end = longer_bar.time + bar_length
        inside = [bar for bar in bars if longer_bar.time <= bar.time < end]
        assert longer_bar.open == inside[0].open
        assert longer_bar.high == max(bar.high for bar in inside)
        assert longer_bar.low == min(bar.low for bar in inside)
        assert longer_bar.close == inside[-1].close
        assert longer_bar.volume == len(inside) * Decimal("0.1")
