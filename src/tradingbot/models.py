"""Basic data types for the trading bot."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class Instrument:
    """Something that can be traded, with its smallest price and amount steps."""

    symbol: str
    source: str
    price_step: Decimal
    amount_step: Decimal


@dataclass(frozen=True)
class Bar:
    """The prices and the volume of one symbol during one time period."""

    symbol: str
    # The start of the bar, in UTC.
    time: datetime
    # Prices are whole numbers: the real price multiplied by the price scale of the instrument.
    # For example, with a price step of 0.001 the scale is 1000, so 48231971 means 48231.971.
    open: int
    high: int
    low: int
    close: int
    volume: Decimal
