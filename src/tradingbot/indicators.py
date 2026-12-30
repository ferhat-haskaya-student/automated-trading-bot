"""Calculations on past prices that help to make trading decisions."""

from collections import deque


class IntegerSMA:
    """A simple moving average for whole-number prices, kept as a running total."""

    # There is no method that returns the average, because a division could need rounding.
    # The average is the total divided by the window, so two averages can be compared exactly
    # with only their totals and windows.
    # Each new price needs at most one addition and one subtraction. The other prices are not
    # read again, so every price takes the same time, no matter how large the window is.

    def __init__(self, window: int) -> None:
        """Start without any prices."""
        self.window = window
        self.total = 0
        self.prices: deque[int] = deque()

    def add(self, price: int) -> None:
        """Add a new price and remove the oldest one when there are too many."""
        self.prices.append(price)
        self.total += price
        if len(self.prices) > self.window:
            oldest_price = self.prices.popleft()
            self.total -= oldest_price

    def is_full(self) -> bool:
        """Tell whether the window has enough prices."""
        return len(self.prices) == self.window
