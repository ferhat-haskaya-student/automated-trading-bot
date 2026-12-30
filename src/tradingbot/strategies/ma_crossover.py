"""A strategy that trades when a short and a long moving average cross."""

from tradingbot.indicators import IntegerSMA
from tradingbot.models import Bar, Signal


class MACrossover:
    """Give a signal when the short average moves above or below the long average."""

    def __init__(self, short_window: int, long_window: int) -> None:
        """Create both averages without any prices."""
        self.short_average = IntegerSMA(short_window)
        self.long_average = IntegerSMA(long_window)
        self.last_difference: int | None = None

    def on_bar(self, bar: Bar) -> Signal:
        """Add the close price to both averages and return a signal."""
        self.short_average.add(bar.close)
        self.long_average.add(bar.close)
        if not self.long_average.is_full():
            return Signal.NONE

        new_difference = self.calculate_difference()
        signal = self.find_signal(new_difference)
        self.last_difference = new_difference
        return signal

    def calculate_difference(self) -> int:
        """Return a number above zero if the short average is higher, below zero if it is lower."""
        # The averages are short total / short window and long total / long window.
        # Multiplying both by the two windows does not change which one is higher.
        # The result stays a whole number, so nothing is rounded and no crossing is missed.
        short_side = self.short_average.total * self.long_average.window
        long_side = self.long_average.total * self.short_average.window
        return short_side - long_side

    def find_signal(self, new_difference: int) -> Signal:
        """Compare the new difference with the last one and return a signal."""
        # The first difference has nothing to be compared with.
        if self.last_difference is None:
            return Signal.NONE
        if self.last_difference <= 0 and new_difference > 0:
            return Signal.BUY
        if self.last_difference >= 0 and new_difference < 0:
            return Signal.SELL
        return Signal.NONE
