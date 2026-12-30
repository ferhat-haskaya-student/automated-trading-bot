"""The methods that every broker must have."""

from decimal import Decimal
from typing import Protocol

from tradingbot.models import Account, Bar, Fill, Position


class Broker(Protocol):
    """Something that takes orders and holds the account."""

    def on_bar(self, bar: Bar) -> list[Fill]:
        """Read the next bar and return the trades that happened."""

    def get_account(self) -> Account:
        """Return the cash and the equity."""

    def get_position(self, symbol: str) -> Position:
        """Return the position of a symbol."""

    def submit_entry(self, symbol: str, amount: Decimal, order_id: str) -> None:
        """Order to buy an amount of a symbol."""

    def submit_exit(self, symbol: str, order_id: str) -> None:
        """Order to sell the whole position of a symbol."""
