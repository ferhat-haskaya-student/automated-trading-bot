"""The methods that every recorder must have."""

from datetime import datetime
from decimal import Decimal
from typing import Protocol

from tradingbot.models import Fill, OrderRecord


class Recorder(Protocol):
    """Something that keeps the orders, the trades, and the equity."""

    def record_order(self, order: OrderRecord) -> None:
        """Keep an order that was sent or blocked."""

    def record_fill(self, fill: Fill) -> None:
        """Keep a finished trade."""

    def record_equity(self, time: datetime, equity: Decimal) -> None:
        """Keep the equity after a bar."""
