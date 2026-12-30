"""Tests for the moving average."""

import random

import pytest

from tradingbot.indicators import IntegerSMA


def make_random_prices() -> list[int]:
    """Create 500 whole-number prices that are the same in every run."""
    generator = random.Random(42)
    prices = []
    for _ in range(500):
        prices.append(generator.randint(1, 100_000_000))
    return prices


@pytest.mark.parametrize("window", [1, 7, 30])
def test_total_matches_sum_of_last_prices(window: int) -> None:
    """Check that the running total equals a new sum after every price."""
    prices = make_random_prices()
    average = IntegerSMA(window)
    for index, price in enumerate(prices):
        average.add(price)
        prices_so_far = prices[: index + 1]
        assert average.total == sum(prices_so_far[-window:])


@pytest.mark.parametrize("window", [1, 7, 30])
def test_is_full_exactly_when_enough_prices_were_added(window: int) -> None:
    """Check that the window is full from the right price on."""
    average = IntegerSMA(window)
    assert not average.is_full()
    for count in range(1, window + 5):
        average.add(100)
        assert average.is_full() == (count >= window)


@pytest.mark.parametrize("window", [1, 7, 30])
def test_never_keeps_more_prices_than_the_window(window: int) -> None:
    """Check that old prices are removed."""
    average = IntegerSMA(window)
    for price in make_random_prices():
        average.add(price)
        assert len(average.prices) <= window
