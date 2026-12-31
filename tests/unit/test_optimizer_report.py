"""Tests for the optimizer report, with small made-up rounds."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from tradingbot.config import load_settings
from tradingbot.optimizer import Combination, CombinationResult, Round, RoundResult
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
    number: int, best: CombinationResult | None, start_value: int, end_value: int, test_trades: int
) -> RoundResult:
    """Create a round with 60 training days and 14 test days."""
    train_start = date(2025, 11, 1) + timedelta(days=14 * (number - 1))
    test_start = train_start + timedelta(days=60)
    dates = Round(number, train_start, test_start, test_start + timedelta(days=14))
    # In these rounds, the bot traded whenever the test has trades.
    traded = test_trades > 0
    return RoundResult(dates, best, traded, Decimal(start_value), Decimal(end_value), test_trades)


def make_best(bar_size: str, short_window: int, long_window: int, value: int) -> CombinationResult:
    """Create the best result of a training."""
    return CombinationResult(Combination(bar_size, short_window, long_window), Decimal(value), 12)


# The results of the tests are 2%, 0%, 0%, and -1%.
GAIN = make_round(1, make_best("5Min", 5, 20, 10500), 10000, 10200, 4)
TOO_FEW = make_round(2, None, 10200, 10200, 0)
STAYED_OUT = make_round(3, make_best("1Hour", 15, 60, 9900), 10200, 10200, 0)
LOSS = make_round(4, make_best("15Min", 10, 40, 10100), 10200, 10098, 6)
MIXED_ROUNDS = [GAIN, TOO_FEW, STAYED_OUT, LOSS]


def make_report(round_results: list[RoundResult]) -> OptimizerReport:
    """Create a report with fixed prices and a fixed result of the current settings."""
    prices = UsedPrices(
        first_time=datetime(2025, 12, 31, tzinfo=UTC),
        last_time=datetime(2026, 2, 10, tzinfo=UTC),
        first_open=Decimal(100),
        last_close=Decimal(125),
    )
    current_result = CombinationResult(Combination("1Min", 10, 30), Decimal(9500), 40)
    settings = load_settings(EXAMPLE_PATH)
    return create_optimizer_report(settings, round_results, current_result, prices)


def test_all_rounds_together() -> None:
    """Check the numbers for a mix of traded and not traded rounds."""
    report = make_report(MIXED_ROUNDS)
    assert report.combination_count == 5 * 27
    assert report.first_test_day == date(2025, 12, 31)
    assert report.last_test_day == date(2026, 2, 24)
    assert report.start_value == 10000
    assert report.end_value == 10098
    assert report.profit == 98
    assert report.profit_pct == Decimal("0.98")
    assert report.test_trades == 10
    assert report.rounds_with_gain == 1
    assert report.rounds_without_trading == 2
    assert report.traded_rounds_by_bar_size == {
        "1Min": 0,
        "5Min": 1,
        "15Min": 1,
        "1Hour": 0,
        "2Hour": 0,
    }
    assert report.current_end_value == 9500
    assert report.current_trades == 40
    assert report.coin_change_pct == 25


def test_results_of_single_rounds() -> None:
    """Check that the training is compared with the initial cash and the test with its start."""
    report = make_report(MIXED_ROUNDS)
    assert [line.test_result_pct for line in report.rounds] == [2, 0, 0, -1]
    assert [line.training_result_pct for line in report.rounds] == [5, None, -1, 1]


def test_rounds_without_trading_count_as_zero_percent() -> None:
    """Check the average and the standard deviation for the results 2, 0, 0, and -1."""
    report = make_report(MIXED_ROUNDS)
    assert report.average_test_pct == pytest.approx(0.25)
    # The average of the squares is 5/4, and the square of the average is 1/16.
    assert report.test_pct_deviation == pytest.approx((5 / 4 - 1 / 16) ** 0.5)


def test_table_shows_why_a_round_was_not_traded() -> None:
    """Check the lines of the table and the explanation of both reasons."""
    lines = format_optimizer_report(make_report(MIXED_ROUNDS)).splitlines()
    first_line = lines.index(
        "Round  Test from   Test to     Bar size  Windows     Training      Test  Trades  Reason"
    )
    assert lines[first_line + 1 : first_line + 7] == [
        "    1  2025-12-31  2026-01-13  5Min      5 and 20       5.00%     2.00%       4",
        "    2  2026-01-14  2026-01-27  none      none            none  no trade       0"
        "  too few trades",
        "    3  2026-01-28  2026-02-10  1Hour     15 and 60     -1.00%  no trade       0"
        "  no profit",
        "    4  2026-02-11  2026-02-24  15Min     10 and 40      1.00%    -1.00%       6",
        '"too few trades" means: No combination had enough trades on the training days.',
        '"no profit" means: Even the best combination made no profit on the training days.',
    ]


def test_recommendation_names_the_settings_to_change() -> None:
    """Check that the newest combination is recommended, even if an older one was better."""
    report = make_report(MIXED_ROUNDS)
    assert report.recommended_combination == Combination("15Min", 10, 40)
    assert report.no_trade_reason is None
    lines = format_optimizer_report(report).splitlines()
    first_line = lines.index("Recommendation:      write these values into settings.toml")
    assert lines[first_line + 1 : first_line + 4] == [
        '  bar_size = "15Min"',
        "  short_window = 10",
        "  long_window = 40",
    ]


@pytest.mark.parametrize(
    ("last_round", "expected_reason"),
    [
        (TOO_FEW, "No combination had enough trades on the training days of the last round."),
        (
            STAYED_OUT,
            "Even the best combination made no profit on the training days of the last round.",
        ),
    ],
)
def test_no_trade_in_the_last_round_is_the_recommendation(
    last_round: RoundResult, expected_reason: str
) -> None:
    """Check that an older combination is not recommended instead, and that the reason is shown."""
    report = make_report([GAIN, last_round])
    assert report.recommended_combination is None
    lines = format_optimizer_report(report).splitlines()
    assert "Recommendation:      do not trade now" in lines
    assert expected_reason in lines


def test_files_have_the_time_and_exact_numbers(tmp_path: Path) -> None:
    """Check the names and the content of both files."""
    report = make_report(MIXED_ROUNDS)
    report_path, rounds_path = save_optimizer_report(report, tmp_path / "reports", RUN_TIME)
    assert report_path.name == "optimizer_2026-12-31_14-05-09.json"
    assert rounds_path.name == "optimizer_2026-12-31_14-05-09_rounds.csv"

    saved_report = json.loads(report_path.read_text(encoding="utf-8"))
    assert saved_report["end_value"] == "10098"
    assert saved_report["first_test_day"] == "2025-12-31"
    assert saved_report["bar_sizes"] == ["1Min", "5Min", "15Min", "1Hour", "2Hour"]
    assert saved_report["can_stay_out"] is True
    assert saved_report["recommended_combination"] == {
        "bar_size": "15Min",
        "short_window": 10,
        "long_window": 40,
    }
    assert saved_report["rounds"][0]["end_value"] == "10200"
    assert saved_report["rounds"][1]["short_window"] is None

    # The windows stay whole numbers, although one round has none.
    assert rounds_path.read_text(encoding="utf-8").splitlines() == [
        "number,first_test_day,last_test_day,bar_size,short_window,long_window,"
        "training_result_pct,traded,no_trade_reason,test_result_pct,start_value,end_value,"
        "test_trades",
        "1,2025-12-31,2026-01-13,5Min,5,20,5.00,True,,2.00,10000,10200,4",
        "2,2026-01-14,2026-01-27,,,,,False,too few trades,0,10200,10200,0",
        "3,2026-01-28,2026-02-10,1Hour,15,60,-1.00,False,no profit,0,10200,10200,0",
        "4,2026-02-11,2026-02-24,15Min,10,40,1.00,True,,-1.00,10200,10098,6",
    ]
