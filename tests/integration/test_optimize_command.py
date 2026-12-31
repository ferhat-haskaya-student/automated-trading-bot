"""Tests for the complete optimize command, with the sample prices."""

import json
import logging
import shutil
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest

from tradingbot import cli
from tradingbot.cli import main

SAMPLE_FOLDER = Path(__file__).parents[2] / "sample_data"
HISTORY_PATH = Path("data/history/alpaca/SAMPLE-USD_1Min.parquet")

# The report without its last three lines, which are different in every run.
EXPECTED_REPORT = """\
Optimizer finished
Coin:                SAMPLE/USD
Strategy:            ma_crossover
Training days:       3 per round
Test days:           1 per round
Bar sizes:           1Min, 5Min, 15Min
Combinations:        81
Staying out:         allowed

Round  Test from   Test to     Bar size  Windows     Training      Test  Trades  Reason
    1  2025-11-04  2025-11-04  5Min      25 and 40     -0.33%  no trade       0  no profit
    2  2025-11-05  2025-11-05  5Min      5 and 80      -0.52%  no trade       0  no profit
    3  2025-11-06  2025-11-06  5Min      5 and 60      -0.34%  no trade       0  no profit
    4  2025-11-07  2025-11-07  5Min      20 and 40     -0.39%  no trade       0  no profit
"no profit" means: Even the best combination made no profit on the training days.

Tested days:         2025-11-04 to 2025-11-07
Start value:         10,000.00 USD
End value:           10,000.00 USD
Profit or loss:      0.00 USD (0.00%)
Test trades:         0
Rounds with a gain:  0 of 4
Rounds not traded:   4 of 4
Traded bar sizes:    1Min 0, 5Min 0, 15Min 0
Average test result: 0.00%
Standard deviation:  0.00%

For comparison, on the same days
Current bar size:    1Min
Current windows:     10 and 30
Current end value:   9,442.59 USD (-5.57%)
Current trades:      109
Coin price change:   -6.60%

Recommendation:      do not trade now
Even the best combination made no profit on the training days of the last round.
All results are after fees. Past results are no promise for the future.
"""


@pytest.fixture(autouse=True)
def project_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Prepare a folder with the sample settings and prices, but without API keys."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["tradingbot", "optimize"])
    for name in ["ALPACA_API_KEY", "ALPACA_SECRET_KEY"]:
        monkeypatch.delenv(name, raising=False)
    shutil.copy(SAMPLE_FOLDER / "sample_settings.toml", "settings.toml")
    HISTORY_PATH.parent.mkdir(parents=True)
    shutil.copy(SAMPLE_FOLDER / HISTORY_PATH.name, HISTORY_PATH)
    yield
    close_log_files()


def close_log_files() -> None:
    """Close the log file, because Windows cannot delete open files."""
    logger = logging.getLogger("tradingbot")
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.setLevel(logging.NOTSET)


def change_settings(old_text: str, new_text: str) -> None:
    """Replace one text in the settings file."""
    settings_path = Path("settings.toml")
    text = settings_path.read_text(encoding="utf-8")
    assert text.count(old_text) == 1
    settings_path.write_text(text.replace(old_text, new_text), encoding="utf-8")


def check_failed_command(expected_text: str) -> None:
    """Run the command and check for exit code 1 and one clear line in the log."""
    assert main() == 1
    log_lines = []
    for log_path in sorted(Path("data/logs").glob("*.log")):
        log_lines += log_path.read_text(encoding="utf-8").splitlines()
    assert len(log_lines) == 1
    assert expected_text in log_lines[0]
    assert not Path("reports").exists()


def test_optimize_prints_the_report(capsys: pytest.CaptureFixture[str]) -> None:
    """Check the exit code and the complete text."""
    assert main() == 0
    lines = capsys.readouterr().out.splitlines()
    report_path = next(Path("reports").glob("optimizer_*.json"))
    rounds_path = next(Path("reports").glob("optimizer_*_rounds.csv"))
    assert lines[:-3] == EXPECTED_REPORT.splitlines()
    assert lines[-3:-1] == [
        f"Report file:         {report_path}",
        f"Rounds file:         {rounds_path}",
    ]
    # The time is different in every run.
    assert lines[-1].startswith("Time taken:          0 min ")


def read_report() -> tuple[dict, list[str]]:
    """Return the content of the JSON file and the lines of the CSV file."""
    report_path = next(Path("reports").glob("optimizer_*.json"))
    rounds_path = report_path.with_name(report_path.stem + "_rounds.csv")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    return report, rounds_path.read_text(encoding="utf-8").splitlines()


def test_files_show_that_the_bot_stayed_out() -> None:
    """Check the decision, its reason, and the best combinations in both files."""
    assert main() == 0
    report, lines = read_report()
    assert Decimal(report["end_value"]) == Decimal(10000)
    assert report["rounds_without_trading"] == 4
    assert report["recommended_combination"] is None
    assert report["no_trade_reason"] == "no profit"
    # One line for the column names and one for each round.
    assert len(lines) == 1 + 4
    assert lines[1].startswith("1,2025-11-04,2025-11-04,5Min,25,40,-0.3258")
    assert lines[1].endswith(",False,no profit,0,10000,10000,0")


def test_only_one_bar_size_without_staying_out_gives_the_old_numbers() -> None:
    """Check the exact numbers from before the choice of bar sizes and of staying out."""
    change_settings('bar_sizes = ["1Min", "5Min", "15Min"]', 'bar_sizes = ["1Min"]')
    change_settings("can_stay_out = true", "can_stay_out = false")
    assert main() == 0
    report, lines = read_report()
    assert len(report["rounds"]) == 4
    assert Decimal(report["end_value"]) == Decimal("9840.71283453098235")
    assert round(Decimal(report["profit_pct"]), 12) == Decimal("-1.592871654690")
    assert report["rounds_with_gain"] == 0
    assert report["average_test_pct"] == pytest.approx(-0.4005187, abs=1e-7)
    assert report["test_pct_deviation"] == pytest.approx(0.1411952, abs=1e-7)
    assert Decimal(report["current_end_value"]) == Decimal("9442.59323572037425")
    assert report["current_trades"] == 109
    assert round(Decimal(report["coin_change_pct"]), 6) == Decimal("-6.595355")
    assert report["traded_rounds_by_bar_size"] == {"1Min": 4}
    assert report["recommended_combination"] == {
        "bar_size": "1Min",
        "short_window": 30,
        "long_window": 100,
    }
    assert lines[1].startswith("1,2025-11-04,2025-11-04,1Min,20,100,")


def test_missing_prices_give_error() -> None:
    """Check that the message says how to get the prices."""
    HISTORY_PATH.unlink()
    check_failed_command('Run "tradingbot download" first')


def test_too_short_period_gives_error() -> None:
    """Check that the message names the needed and the available days."""
    change_settings('end = "2025-11-08"', 'end = "2025-11-04"')
    check_failed_command("needs at least 4 days")


def test_ctrl_c_gives_a_message_for_the_optimizer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Check that the message names the optimizer."""

    def stop(*arguments: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "optimize", stop)
    check_failed_command("The optimizer was stopped before it was finished")
