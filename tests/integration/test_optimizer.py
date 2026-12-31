"""Tests for the complete optimizer, with the sample prices."""

import shutil
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from tradingbot.config import Settings, load_settings
from tradingbot.models import Bar
from tradingbot.optimizer import RoundResult, WindowPair, optimize
from tradingbot.storage import get_history_path, read_bars, read_instrument, save_bars

SAMPLE_FOLDER = Path(__file__).parents[2] / "sample_data"
SAMPLE_PRICES = SAMPLE_FOLDER / "SAMPLE-USD_1Min.parquet"
LAST_TEST_START = datetime(2025, 11, 7, tzinfo=UTC)


def create_settings(min_trades: int = 10) -> Settings:
    """Load the sample settings with a chosen number of needed trades."""
    sample = load_settings(SAMPLE_FOLDER / "sample_settings.toml")
    optimizer = replace(sample.optimizer, min_trades=min_trades)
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
def sample_results(sample_folder: Path) -> list[RoundResult]:
    """Run the optimizer only once for all tests that need its normal results."""
    return optimize(create_settings(), sample_folder)


def test_sample_prices_give_the_expected_rounds(sample_results: list[RoundResult]) -> None:
    """Check the chosen pairs, the test trades, and the value after each round."""
    assert [result.chosen.pair for result in sample_results] == [
        WindowPair(20, 100),
        WindowPair(25, 100),
        WindowPair(25, 80),
        WindowPair(30, 100),
    ]
    assert [result.test_trades for result in sample_results] == [7, 9, 9, 7]
    assert sample_results[0].start_value == Decimal(10000)
    for earlier_result, later_result in zip(sample_results, sample_results[1:]):
        assert later_result.start_value == earlier_result.end_value
    assert sample_results[-1].end_value == Decimal("9840.71283453098235")


def test_test_prices_are_not_used_for_choosing(
    tmp_path: Path, sample_results: list[RoundResult]
) -> None:
    """Check that other prices in the last test change its result, but not the chosen pairs."""
    changed_bars = []
    for bar in read_bars(SAMPLE_PRICES):
        if bar.time >= LAST_TEST_START:
            bar = double_prices(bar)
        changed_bars.append(bar)
    instrument = read_instrument(SAMPLE_PRICES)
    save_bars(create_price_path(tmp_path), instrument, "1Min", changed_bars)

    changed_results = optimize(create_settings(), tmp_path)
    assert [result.chosen for result in changed_results] == [
        result.chosen for result in sample_results
    ]
    # Without this check, the test would also pass if the prices were not really changed.
    assert changed_results[-1].end_value != sample_results[-1].end_value


def test_too_few_trades_keep_the_cash(sample_folder: Path) -> None:
    """Check that nothing is traded if no pair can reach the needed trades."""
    results = optimize(create_settings(min_trades=100_000), sample_folder)
    assert len(results) == 4
    for result in results:
        assert result.chosen is None
        assert result.test_trades == 0
        assert result.end_value == Decimal(10000)


def test_two_runs_give_the_same_results(
    sample_folder: Path, sample_results: list[RoundResult]
) -> None:
    """Check that the parallel training does not change anything."""
    assert optimize(create_settings(), sample_folder) == sample_results
