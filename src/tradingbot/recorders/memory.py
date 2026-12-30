"""A recorder that keeps everything in memory."""

from datetime import datetime
from decimal import Decimal

from tradingbot.models import Fill, OrderRecord


class MemoryRecorder:
    """Keep the orders, the trades, and the equity in lists."""

    def __init__(self) -> None:
        """Start with empty lists."""
        self.orders: list[OrderRecord] = []
        self.fills: list[Fill] = []
        self.equities: list[tuple[datetime, Decimal]] = []

    def record_order(self, order: OrderRecord) -> None:
        """Keep an order that was sent or blocked."""
        self.orders.append(order)

    def record_fill(self, fill: Fill) -> None:
        """Keep a finished trade."""
        self.fills.append(fill)

    def record_equity(self, time: datetime, equity: Decimal) -> None:
        """Keep the equity after a bar."""
        self.equities.append((time, equity))
