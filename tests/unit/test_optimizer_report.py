"""Tests for the optimizer report, with small made-up rounds."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from tradingbot.config import load_settings
from tradingbot.optimizer import PairResult, Round, RoundResult, WindowPair
from tradingbot.optimizer_report import (
    OptimizerReport,
    create_optimizer_report,
    format_optimizer_report,
    save_optimizer_report,
)
from tradingbot.report import UsedPrices

EXAMPLE_PATH = Path(__file__).parents[2] / "settings.example.toml"
RUN_TIME = datetime(2026, 12, 31, 14, 5, 9, tzinfo=UTC)


def make_round(
    number: int, chosen: PairResult | None, start_value: int, end_value: int, test_trades: int
) -> RoundResult:
    """Create a round with 60 training days and 14 test days."""
    train_start = date(2025, 11, 1) + timedelta(days=14 * (number - 1))
    test_start = train_start + timedelta(days=60)
    dates = Round(number, train_start, test_start, test_start + timedelta(days=14))
    return RoundResult(dates, chosen, Decimal(start_value), Decimal(end_value), test_trades)


# The results of the tests are 2%, 0%, and -1%.
GAIN = make_round(1, PairResult(WindowPair(5, 20), Decimal(10500), 12), 10000, 10200, 4)
NO_PAIR = make_round(2, None, 10200, 10200, 0)
LOSS = make_round(3, PairResult(WindowPair(10, 40), Decimal(9900), 15), 10200, 10098, 6)


def make_report(round_results: list[RoundResult]) -> OptimizerReport:
    """Create a report with fixed prices and a fixed result of the current settings."""
    prices = UsedPrices(
        first_time=datetime(2025, 12, 31, tzinfo=UTC),
        last_time=datetime(2026, 2, 10, tzinfo=UTC),
        first_open=Decimal(100),
        last_close=Decimal(125),
    )
    current_result = PairResult(WindowPair(10, 30), Decimal(9500), 40)
    settings = load_settings(EXAMPLE_PATH)
    return create_optimizer_report(settings, round_results, current_result, prices)


def test_all_rounds_together() -> None:
    """Check the numbers for a gain, a round without a pair, and a loss."""
    report = make_report([GAIN, NO_PAIR, LOSS])
    assert report.pair_count == 27
    assert report.first_test_day == date(2025, 12, 31)
    assert report.last_test_day == date(2026, 2, 10)
    assert report.start_value == 10000
    assert report.end_value == 10098
    assert report.profit == 98
    assert report.profit_pct == Decimal("0.98")
    assert report.test_trades == 10
    assert report.rounds_with_gain == 1
    assert report.current_end_value == 9500
    assert report.current_trades == 40
    assert report.coin_change_pct == 25


def test_results_of_single_rounds() -> None:
    """Check that the training is compared with the initial cash and the test with its start."""
    report = make_report([GAIN, NO_PAIR, LOSS])
    assert [line.test_result_pct for line in report.rounds] == [2, 0, -1]
    assert [line.training_result_pct for line in report.rounds] == [5, None, -1]


def test_average_and_standard_deviation() -> None:
    """Check both statistics for the results 2, 0, and -1."""
    report = make_report([GAIN, NO_PAIR, LOSS])
    assert report.average_test_pct == pytest.approx(1 / 3)
    # The average of the squared distances is 14/9.
    assert report.test_pct_deviation == pytest.approx((14 / 9) ** 0.5)


def test_table_shows_none_for_a_round_without_a_pair() -> None:
    """Check the lines of the table."""
    lines = format_optimizer_report(make_report([GAIN, NO_PAIR, LOSS])).splitlines()
    first_line = lines.index(
        "Round  First test day  Last test day  Windows     Training      Test  Trades"
    )
    assert lines[first_line + 1 : first_line + 4] == [
        "    1  2025-12-31      2026-01-13     5 and 20       5.00%     2.00%       4",
        "    2  2026-01-14      2026-01-27     none            none     0.00%       0",
        "    3  2026-01-28      2026-02-10     10 and 40     -1.00%    -1.00%       6",
    ]


def test_recommendation_is_the_pair_of_the_last_round() -> None:
    """Check that the newest pair is recommended, even if an older one was better."""
    report = make_report([GAIN, NO_PAIR, LOSS])
    assert report.recommended_pair == WindowPair(10, 40)
    text = format_optimizer_report(report)
    assert "Recommended windows: 10 and 40" in text
    assert "You can write these windows into settings.toml" in text


def test_no_recommendation_without_a_pair_in_the_last_round() -> None:
    """Check that an older pair is not recommended instead."""
    report = make_report([GAIN, NO_PAIR])
    assert report.recommended_pair is None
    text = format_optimizer_report(report)
    assert "Recommended windows: none" in text
    assert "settings.toml" not in text


def test_files_have_the_time_and_exact_numbers(tmp_path: Path) -> None:
    """Check the names and the content of both files."""
    report = make_report([GAIN, NO_PAIR, LOSS])
    report_path, rounds_path = save_optimizer_report(report, tmp_path / "reports", RUN_TIME)
    assert report_path.name == "optimizer_2026-12-31_14-05-09.json"
    assert rounds_path.name == "optimizer_2026-12-31_14-05-09_rounds.csv"

    saved_report = json.loads(report_path.read_text(encoding="utf-8"))
    assert saved_report["end_value"] == "10098"
    assert saved_report["first_test_day"] == "2025-12-31"
    assert saved_report["recommended_pair"] == {"short_window": 10, "long_window": 40}
    assert saved_report["rounds"][0]["end_value"] == "10200"
    assert saved_report["rounds"][1]["short_window"] is None

    lines = rounds_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4
    # The windows stay whole numbers, although one round has none.
    assert lines[1] == "1,2025-12-31,2026-01-13,5,20,5.00,2.00,10000,10200,4"
    assert lines[2] == "2,2026-01-14,2026-01-27,,,,0,10200,10200,0"
