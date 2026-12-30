"""Basic data types for the trading bot."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum


class Signal(Enum):
    """What a strategy wants to do after a bar."""

    BUY = "buy"
    SELL = "sell"
    NONE = "none"


class Side(Enum):
    """The direction of a trade."""

    BUY = "buy"
    SELL = "sell"


class Purpose(Enum):
    """The reason for an order."""

    ENTRY = "entry"
    STOP = "stop"
    EXIT = "exit"


class PositionState(Enum):
    """The step a position is in, from no coins to a finished sale."""

    FLAT = "flat"
    ENTRY_PENDING = "entry_pending"
    OPEN = "open"
    EXIT_PENDING = "exit_pending"


class OrderStatus(Enum):
    """What happened to an order."""

    SUBMITTED = "submitted"
    BLOCKED = "blocked"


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


@dataclass(frozen=True)
class OrderRecord:
    """An order that was sent to the broker or blocked by the risk rules."""

    order_id: str
    symbol: str
    # The start of the bar with the signal, in UTC.
    time: datetime
    side: Side
    purpose: Purpose
    amount: Decimal
    status: OrderStatus
    # Why the order was blocked. The text is empty if it was allowed.
    reason: str


@dataclass(frozen=True)
class Fill:
    """A finished trade."""

    order_id: str
    symbol: str
    # The start of the bar in which the trade happened, in UTC.
    time: datetime
    side: Side
    purpose: Purpose
    price: int
    # The traded amount before the fee is taken.
    amount: Decimal
    fee: Decimal
    fee_asset: str


@dataclass(frozen=True)
class Position:
    """The held amount of one symbol, with its entry price and stop price."""

    symbol: str
    state: PositionState
    amount: Decimal
    # Both prices are None when there is no open position.
    entry_price: int | None
    stop_price: int | None


@dataclass(frozen=True)
class Account:
    """The free cash and the value of the whole account."""

    cash: Decimal
    equity: Decimal
