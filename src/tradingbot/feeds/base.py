"""What every price feed must have."""

from collections.abc import Iterator
from typing import Protocol

from tradingbot.models import Bar, Instrument


class PriceFeed(Protocol):
    """Something that gives the price bars of one instrument."""

    instrument: Instrument

    def bars(self) -> Iterator[Bar]:
        """Give the bars one by one, from the oldest to the newest."""
