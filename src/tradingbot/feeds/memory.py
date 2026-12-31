"""A price feed that gives bars from a list."""

from collections.abc import Iterator

from tradingbot.models import Bar, Instrument


class MemoryFeed:
    """Give bars that are already in memory."""

    def __init__(self, instrument: Instrument, bars: list[Bar]) -> None:
        """Remember the instrument and its bars."""
        self.instrument = instrument
        self.bar_list = bars

    def bars(self) -> Iterator[Bar]:
        """Give the bars one by one, from the oldest to the newest."""
        return iter(self.bar_list)
