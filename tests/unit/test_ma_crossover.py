"""Tests for the moving average crossover strategy."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from tradingbot.models import Bar, Signal
from tradingbot.strategies.ma_crossover import MACrossover

BUY = Signal.BUY
SELL = Signal.SELL
NONE = Signal.NONE


def make_bars(prices: list[int]) -> list[Bar]:
    """Turn a list of prices into bars that are one minute apart."""
    bars = []
    time = datetime(2025, 11, 1, tzinfo=UTC)
    for price in prices:
        bars.append(Bar("BTC/USD", time, price, price, price, price, Decimal("1")))
        time += timedelta(minutes=1)
    return bars


def get_signals(prices: list[int], short_window: int, long_window: int) -> list[Signal]:
    """Give all prices to a new strategy and return its signals."""
    strategy = MACrossover(short_window, long_window)
    signals = []
    for bar in make_bars(prices):
        signals.append(strategy.on_bar(bar))
    return signals


def test_design_example_gives_one_buy_and_one_sell() -> None:
    """Check the example from the design with a BUY at bar 4 and a SELL at bar 7."""
    signals = get_signals([10, 10, 10, 13, 15, 12, 9], 2, 3)
    assert signals == [NONE, NONE, NONE, BUY, NONE, NONE, SELL]


def test_equal_averages_alone_give_no_signal() -> None:
    """Check that equal averages at bar 6 give no signal and do not hide the SELL at bar 7."""
    signals = get_signals([10, 10, 10, 13, 13, 13, 10], 2, 3)
    assert signals == [NONE, NONE, NONE, BUY, NONE, NONE, SELL]


def test_prices_that_never_change_give_no_signal() -> None:
    """Check that a flat price never gives a signal."""
    assert get_signals([10] * 20, 2, 3) == [NONE] * 20


def test_very_large_prices_with_a_tiny_change_give_buy() -> None:
    """Check that a change of 1 is seen even when the prices are very large."""
    # As floats, 10**18 and 10**18 + 1 are the same number, so floats would see no difference here.
    large_price = 10**18
    prices = [large_price, large_price, large_price, large_price + 1]
    assert get_signals(prices, 2, 3) == [NONE, NONE, NONE, BUY]


def test_no_signal_before_the_long_window_is_full() -> None:
    """Check that a strong price drop gives no signal while prices are missing."""
    # Without the check for a full window, the drop would already give a SELL at bar 4.
    assert get_signals([100, 100, 1, 1], 2, 5) == [NONE] * 4
