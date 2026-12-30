"""The methods that every trading strategy must have."""

from typing import Protocol

from tradingbot.models import Bar, Signal


# A Protocol describes which methods a class must have. Any class with a matching on_bar method
# counts as a Strategy, without inheriting from it, so other code can work with every strategy.
class Strategy(Protocol):
    """Something that reads bars one by one and gives trading signals."""

    def on_bar(self, bar: Bar) -> Signal:
        """Read the next bar and return a signal."""
