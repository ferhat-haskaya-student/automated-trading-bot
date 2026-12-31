"""Build longer price bars from 1-minute bars."""

from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from tradingbot.models import Bar

# Any midnight in UTC works here, because every bar length fits into a day without a rest.
CLOCK_START = datetime(2000, 1, 1, tzinfo=UTC)


def build_longer_bars(bars: Iterable[Bar], bar_length: timedelta) -> Iterator[Bar]:
    """Join the bars of each time group into one longer bar."""
    # This is a generator, so only the bars of the current group are in memory.
    group: list[Bar] = []
    group_start = None
    for bar in bars:
        bar_group_start = find_group_start(bar.time, bar_length)
        if group and bar_group_start != group_start:
            yield join_bars(group, group_start)
            group = []
        group_start = bar_group_start
        group.append(bar)
    # No other bar follows the last group, so it is given back here.
    if group:
        yield join_bars(group, group_start)


def find_group_start(time: datetime, bar_length: timedelta) -> datetime:
    """Return the start of the group on the UTC clock, such as 14:00 for 14:37 and one hour."""
    time_inside_group = (time - CLOCK_START) % bar_length
    return time - time_inside_group


def join_bars(group: list[Bar], group_start: datetime) -> Bar:
    """Join the bars of one group into one bar."""
    volume = Decimal(0)
    for bar in group:
        volume += bar.volume
    return Bar(
        symbol=group[0].symbol,
        # The first minutes of a group can be missing in the file. With the time of the first saved
        # minute, the bar from 14:00 to 14:59 could be called 14:02, and its end would be unclear.
        # The start of the group keeps all bars on the same clock.
        time=group_start,
        open=group[0].open,
        high=max(bar.high for bar in group),
        low=min(bar.low for bar in group),
        close=group[-1].close,
        volume=volume,
    )
