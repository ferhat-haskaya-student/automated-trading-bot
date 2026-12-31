"""Tests for the single steps of the optimizer."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from tradingbot.config import ConfigError, Settings, load_settings
from tradingbot.models import Bar, Instrument
from tradingbot.optimizer import (
    Combination,
    CombinationResult,
    choose_best,
    create_combinations,
    create_rounds,
    run_combination,
    should_trade,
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


def run_prices(
    settings: Settings, warmup_prices: list[int], prices: list[int]
) -> CombinationResult:
    """Run the windows 2 and 3 on bars that are one minute apart."""
    bars = []
    time = datetime(2025, 11, 1, tzinfo=UTC)
    for price in warmup_prices + prices:
        whole_price = price * 1000
        bars.append(
            Bar("BTC/USD", time, whole_price, whole_price, whole_price, whole_price, Decimal(1))
        )
        time += timedelta(minutes=1)
    warmup_bars = bars[: len(warmup_prices)]
    test_bars = bars[len(warmup_prices) :]
    return run_combination(
        settings, INSTRUMENT, test_bars, warmup_bars, Combination("1Min", 2, 3), CASH
    )


def make_result(short_window: int, end_value: int | str, finished_trades: int) -> CombinationResult:
    """Create a result of a training."""
    return CombinationResult(
        Combination("1Min", short_window, 100), Decimal(end_value), finished_trades
    )


def test_one_bar_size_gives_27_combinations(settings: Settings) -> None:
    """Check the number, the order of the windows, and the last values of the ranges."""
    combinations = create_combinations(replace(settings.optimizer, bar_sizes=("1Min",)))
    assert len(combinations) == 27
    assert len(set(combinations)) == 27
    for combination in combinations:
        assert combination.short_window < combination.long_window
    assert Combination("1Min", 30, 100) in combinations


def test_combinations_keep_the_order_of_the_bar_sizes(settings: Settings) -> None:
    """Check that all windows of one bar size come before the next bar size."""
    combinations = create_combinations(replace(settings.optimizer, bar_sizes=("1Hour", "1Min")))
    bar_sizes = [combination.bar_size for combination in combinations]
    assert bar_sizes == ["1Hour"] * 27 + ["1Min"] * 27
    assert combinations[0] == Combination("1Hour", 5, 20)
    assert combinations[27] == Combination("1Min", 5, 20)


def test_ranges_without_valid_windows_give_error(settings: Settings) -> None:
    """Check short windows that are equal to or larger than every long window."""
    ranges = replace(settings.optimizer, short_range=(20, 30, 5), long_range=(10, 20, 10))
    with pytest.raises(ConfigError, match="give no pair"):
        create_combinations(ranges)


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


def test_result_with_too_few_trades_is_ignored() -> None:
    """Check that the highest value does not win with 9 of 10 needed trades."""
    results = [make_result(5, 300, 9), make_result(10, 100, 10)]
    assert choose_best(results, 10) == results[1]


def test_first_result_wins_a_tie() -> None:
    """Check that an equal value does not replace the first one."""
    results = [make_result(5, 100, 10), make_result(10, 100, 20)]
    assert choose_best(results, 10) == results[0]


def test_no_result_with_enough_trades_gives_none() -> None:
    """Check that nothing is chosen."""
    assert choose_best([make_result(5, 100, 9)], 10) is None


# The initial cash is 10000, so the third value is a profit of exactly 0.
@pytest.mark.parametrize(
    ("end_value", "can_stay_out", "expected_decision"),
    [
        ("10000.01", True, True),
        ("9999.99", True, False),
        ("10000", True, False),
        ("10000", False, True),
        ("9000", False, True),
    ],
)
def test_bot_only_stays_out_without_a_profit(
    settings: Settings, end_value: str, can_stay_out: bool, expected_decision: bool
) -> None:
    """Check the decision for a small profit, no profit, and a loss."""
    settings = replace(settings, optimizer=replace(settings.optimizer, can_stay_out=can_stay_out))
    assert should_trade(settings, make_result(5, end_value, 10)) is expected_decision


@pytest.mark.parametrize("can_stay_out", [True, False])
def test_no_combination_with_enough_trades_is_not_traded(
    settings: Settings, can_stay_out: bool
) -> None:
    """Check that nothing can be traded when no combination was chosen."""
    settings = replace(settings, optimizer=replace(settings.optimizer, can_stay_out=can_stay_out))
    assert should_trade(settings, None) is False


def test_nothing_is_traded_on_warmup_bars(settings: Settings) -> None:
    """Check that a buy signal inside the warm-up is ignored."""
    # The averages cross at the price of 13, as in the design example.
    result = run_prices(settings, [10, 10, 10, 13], [15, 15, 15])
    assert result == CombinationResult(Combination("1Min", 2, 3), CASH, 0)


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
