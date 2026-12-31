"""Tests for the single steps of the optimizer."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from tradingbot.config import ConfigError, Settings, load_settings
from tradingbot.models import Bar, Instrument
from tradingbot.optimizer import (
    PairResult,
    WindowPair,
    choose_best,
    create_pairs,
    create_rounds,
    run_pair,
)

EXAMPLE_PATH = Path(__file__).parents[2] / "settings.example.toml"
INSTRUMENT = Instrument("BTC/USD", "alpaca", Decimal("0.001"), Decimal("0.000000001"))
CASH = Decimal(10000)
START = date(2025, 11, 1)
END = date(2026, 11, 1)


@pytest.fixture
def settings() -> Settings:
    """Load the example settings with a stop-loss that is far away."""
    example = load_settings(EXAMPLE_PATH)
    return replace(example, risk=replace(example.risk, stop_loss_pct=Decimal(50)))


def run_prices(settings: Settings, warmup_prices: list[int], prices: list[int]) -> PairResult:
    """Run the windows 2 and 3 on bars that are one minute apart."""
    bars = []
    time = datetime(2025, 11, 1, tzinfo=UTC)
    for price in warmup_prices + prices:
        whole_price = price * 1000
        bars.append(
            Bar("BTC/USD", time, whole_price, whole_price, whole_price, whole_price, Decimal(1))
        )
        time += timedelta(minutes=1)
    warmup_count = len(warmup_prices)
    return run_pair(
        settings, INSTRUMENT, bars[warmup_count:], bars[:warmup_count], WindowPair(2, 3), CASH
    )


def make_result(short_window: int, end_value: int, finished_trades: int) -> PairResult:
    """Create a result of a training."""
    return PairResult(WindowPair(short_window, 100), Decimal(end_value), finished_trades)


def test_default_ranges_give_27_pairs(settings: Settings) -> None:
    """Check the number of pairs, their order of windows, and the last values of the ranges."""
    pairs = create_pairs(settings.optimizer)
    assert len(pairs) == 27
    assert len(set(pairs)) == 27
    for pair in pairs:
        assert pair.short_window < pair.long_window
    assert WindowPair(30, 100) in pairs


def test_ranges_without_a_valid_pair_give_error(settings: Settings) -> None:
    """Check short windows that are equal to or larger than every long window."""
    ranges = replace(settings.optimizer, short_range=(20, 30, 5), long_range=(10, 20, 10))
    with pytest.raises(ConfigError, match="give no pair"):
        create_pairs(ranges)


def test_one_year_gives_21_rounds() -> None:
    """Check the number of rounds and the first and the last date of the tests."""
    rounds = create_rounds(START, END, 60, 14)
    assert [one_round.number for one_round in rounds] == list(range(1, 22))
    assert rounds[0].train_start == START
    assert rounds[0].test_start == date(2025, 12, 31)
    assert rounds[-1].test_end == date(2026, 10, 21)


def test_test_days_have_no_overlap_and_no_gap() -> None:
    """Check that every test starts on the day when the test before it ends."""
    rounds = create_rounds(START, END, 60, 14)
    for one_round in rounds:
        assert one_round.test_start - one_round.train_start == timedelta(days=60)
        assert one_round.test_end - one_round.test_start == timedelta(days=14)
    for earlier_round, later_round in zip(rounds, rounds[1:]):
        assert later_round.test_start == earlier_round.test_end


def test_period_with_exactly_one_round() -> None:
    """Check that the shortest possible period is enough."""
    assert len(create_rounds(START, START + timedelta(days=74), 60, 14)) == 1


def test_too_short_period_gives_error() -> None:
    """Check that the error names the needed and the available days."""
    with pytest.raises(ConfigError, match="at least 74 days.* only 73 days"):
        create_rounds(START, START + timedelta(days=73), 60, 14)


def test_highest_value_wins() -> None:
    """Check that the best result can be in the middle."""
    results = [make_result(5, 100, 10), make_result(10, 300, 10), make_result(15, 200, 10)]
    assert choose_best(results, 10) == results[1]


def test_pair_with_too_few_trades_is_ignored() -> None:
    """Check that the highest value does not win with 9 of 10 needed trades."""
    results = [make_result(5, 300, 9), make_result(10, 100, 10)]
    assert choose_best(results, 10) == results[1]


def test_first_pair_wins_a_tie() -> None:
    """Check that an equal value does not replace the first one."""
    results = [make_result(5, 100, 10), make_result(10, 100, 20)]
    assert choose_best(results, 10) == results[0]


def test_no_pair_with_enough_trades_gives_none() -> None:
    """Check that no pair is chosen."""
    assert choose_best([make_result(5, 100, 9)], 10) is None


def test_nothing_is_traded_on_warmup_bars(settings: Settings) -> None:
    """Check that a buy signal inside the warm-up is ignored."""
    # The averages cross at the price of 13, as in the design example.
    result = run_prices(settings, [10, 10, 10, 13], [15, 15, 15])
    assert result == PairResult(WindowPair(2, 3), CASH, 0)


def test_signal_on_first_bar_after_warmup_works(settings: Settings) -> None:
    """Check that the bot buys after the first bar, with the result of the design example."""
    result = run_prices(settings, [10, 10, 10, 10], [13, 15, 12, 9, 8])
    assert result.finished_trades == 1
    assert result.end_value == Decimal("9458.4653846104")


def test_held_coins_are_counted_with_the_fee(settings: Settings) -> None:
    """Check the end value when the coins are not sold."""
    result = run_prices(settings, [10, 10, 10, 10], [13, 15, 20])
    cash = CASH - Decimal("76.923076923") * 15
    coin_value = Decimal("76.730769230") * 20
    fee = coin_value * Decimal("0.0025")
    assert result.finished_trades == 0
    assert result.end_value == cash + coin_value - fee
