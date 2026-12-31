"""Tests for the complete optimizer, with the sample prices."""

import shutil
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from tradingbot.config import Settings, load_settings
from tradingbot.models import Bar
from tradingbot.optimizer import Combination, Round, RoundResult, optimize, read_warmup_bars
from tradingbot.storage import get_history_path, read_bars, read_instrument, save_bars

SAMPLE_FOLDER = Path(__file__).parents[2] / "sample_data"
SAMPLE_PRICES = SAMPLE_FOLDER / "SAMPLE-USD_1Min.parquet"
SAMPLE_BAR_SIZES = ("1Min", "5Min", "15Min")
LAST_TEST_START = datetime(2025, 11, 7, tzinfo=UTC)


def create_settings(bar_sizes: tuple[str, ...], can_stay_out: bool) -> Settings:
    """Load the sample settings with other bar sizes and another choice for staying out."""
    sample = load_settings(SAMPLE_FOLDER / "sample_settings.toml")
    optimizer = replace(sample.optimizer, bar_sizes=bar_sizes, can_stay_out=can_stay_out)
    return replace(sample, optimizer=optimizer)


def create_price_path(data_folder: Path) -> Path:
    """Create the folder for the prices and return the path of the price file."""
    path = get_history_path(data_folder, "alpaca", "SAMPLE/USD", "1Min")
    path.parent.mkdir(parents=True)
    return path


def double_prices(bar: Bar) -> Bar:
    """Return the bar with prices that are twice as high."""
    return replace(bar, open=bar.open * 2, high=bar.high * 2, low=bar.low * 2, close=bar.close * 2)


@pytest.fixture(scope="module")
def sample_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Copy the sample prices into a data folder."""
    data_folder = tmp_path_factory.mktemp("data")
    shutil.copy(SAMPLE_PRICES, create_price_path(data_folder))
    return data_folder


@pytest.fixture(scope="module")
def changed_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Save the sample prices with other prices in the test day of the last round."""
    changed_bars = []
    for bar in read_bars(SAMPLE_PRICES):
        if bar.time >= LAST_TEST_START:
            bar = double_prices(bar)
        changed_bars.append(bar)
    data_folder = tmp_path_factory.mktemp("changed")
    instrument = read_instrument(SAMPLE_PRICES)
    save_bars(create_price_path(data_folder), instrument, "1Min", changed_bars)
    return data_folder


# These two fixtures run only once for all tests that need their results.
@pytest.fixture(scope="module")
def always_trading_results(sample_folder: Path) -> list[RoundResult]:
    """Run the optimizer with all bar sizes of the sample and without staying out."""
    return optimize(create_settings(SAMPLE_BAR_SIZES, False), sample_folder)


@pytest.fixture(scope="module")
def staying_out_results(sample_folder: Path) -> list[RoundResult]:
    """Run the optimizer with all bar sizes of the sample and with staying out."""
    return optimize(create_settings(SAMPLE_BAR_SIZES, True), sample_folder)


def get_best_combinations(results: list[RoundResult]) -> list[Combination]:
    """Return the best combination of every round."""
    return [result.best.combination for result in results]


def test_one_bar_size_gives_the_old_results(sample_folder: Path) -> None:
    """Check that only 1-minute bars give the same numbers as before the choice of bar sizes."""
    results = optimize(create_settings(("1Min",), False), sample_folder)
    assert get_best_combinations(results) == [
        Combination("1Min", 20, 100),
        Combination("1Min", 25, 100),
        Combination("1Min", 25, 80),
        Combination("1Min", 30, 100),
    ]
    assert [result.test_trades for result in results] == [7, 9, 9, 7]
    assert results[0].start_value == Decimal(10000)
    for earlier_result, later_result in zip(results, results[1:]):
        assert later_result.start_value == earlier_result.end_value
    assert results[-1].end_value == Decimal("9840.71283453098235")


def test_best_bar_size_is_chosen(always_trading_results: list[RoundResult]) -> None:
    """Check the bar size, the windows, the test trades, and the value at the end."""
    assert get_best_combinations(always_trading_results) == [
        Combination("5Min", 25, 40),
        Combination("5Min", 5, 80),
        Combination("5Min", 5, 60),
        Combination("5Min", 20, 40),
    ]
    assert [result.test_trades for result in always_trading_results] == [3, 1, 2, 3]
    assert always_trading_results[-1].end_value == Decimal("9958.699865064960175")


def test_bot_stays_out_and_keeps_its_money(
    always_trading_results: list[RoundResult], staying_out_results: list[RoundResult]
) -> None:
    """Check that no round is traded, but the best combinations are still in the results."""
    for result in staying_out_results:
        assert result.traded is False
        assert result.test_trades == 0
        assert result.end_value == Decimal(10000)
    assert get_best_combinations(staying_out_results) == get_best_combinations(
        always_trading_results
    )


def test_test_prices_never_change_the_choice(
    changed_folder: Path, always_trading_results: list[RoundResult]
) -> None:
    """Check that other prices in the last test change its result, but not the combinations."""
    changed_results = optimize(create_settings(SAMPLE_BAR_SIZES, False), changed_folder)
    assert [result.best for result in changed_results] == [
        result.best for result in always_trading_results
    ]
    # Without this check, the test would also pass if the prices were not really changed.
    assert changed_results[-1].end_value != always_trading_results[-1].end_value


def test_test_prices_never_change_the_decision_to_stay_out(
    changed_folder: Path, staying_out_results: list[RoundResult]
) -> None:
    """Check that the bot does not start to trade because the prices rise in the last test."""
    changed_results = optimize(create_settings(SAMPLE_BAR_SIZES, True), changed_folder)
    assert changed_results == staying_out_results


def test_too_few_trades_keep_the_cash(sample_folder: Path) -> None:
    """Check that nothing is traded if no combination can reach the needed trades."""
    settings = create_settings(("1Min",), False)
    settings = replace(settings, optimizer=replace(settings.optimizer, min_trades=100_000))
    results = optimize(settings, sample_folder)
    assert len(results) == 4
    for result in results:
        assert result.best is None
        assert result.traded is False
        assert result.test_trades == 0
        assert result.end_value == Decimal(10000)


def test_two_runs_give_the_same_results(
    sample_folder: Path, always_trading_results: list[RoundResult]
) -> None:
    """Check that the parallel training does not change anything."""
    settings = create_settings(SAMPLE_BAR_SIZES, False)
    assert optimize(settings, sample_folder) == always_trading_results


def test_warmup_bars_are_longer_bars() -> None:
    """Check that the warm-up has the bar size of the combination and ends before the test."""
    dates = Round(1, date(2025, 11, 1), date(2025, 11, 4), date(2025, 11, 5))
    bars = read_warmup_bars(SAMPLE_PRICES, dates, Combination("1Hour", 10, 30))
    assert len(bars) == 31
    test_start = datetime(2025, 11, 4, tzinfo=UTC)
    assert bars[0].time == test_start - timedelta(hours=31)
    assert bars[-1].time == test_start - timedelta(hours=1)
