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
    assert lines[:-1] == [
        "Optimizer finished",
        "Coin:                SAMPLE/USD",
        "Strategy:            ma_crossover",
        "Bar size:            1Min",
        "Training days:       3 per round",
        "Test days:           1 per round",
        "Window pairs:        27",
        "",
        "Round  First test day  Last test day  Windows     Training      Test  Trades",
        "    1  2025-11-04      2025-11-04     20 and 100    -1.40%    -0.29%       7",
        "    2  2025-11-05      2025-11-05     25 and 100    -1.52%    -0.38%       9",
        "    3  2025-11-06      2025-11-06     25 and 80     -1.21%    -0.64%       9",
        "    4  2025-11-07      2025-11-07     30 and 100    -1.00%    -0.29%       7",
        "",
        "Tested days:         2025-11-04 to 2025-11-07",
        "Start value:         10,000.00 USD",
        "End value:           9,840.71 USD",
        "Profit or loss:      -159.29 USD (-1.59%)",
        "Test trades:         32",
        "Rounds with a gain:  0 of 4",
        "Average test result: -0.40%",
        "Standard deviation:  0.14%",
        "",
        "For comparison, on the same days",
        "Current windows:     10 and 30",
        "Current end value:   9,442.59 USD (-5.57%)",
        "Current trades:      109",
        "Coin price change:   -6.60%",
        "",
        "Recommended windows: 30 and 100",
        "You can write these windows into settings.toml, as short_window and long_window.",
        "All results are after fees. Past results are no promise for the future.",
        f"Report file:         {report_path}",
        f"Rounds file:         {rounds_path}",
    ]
    # The time is different in every run.
    assert lines[-1].startswith("Time taken:          0 min ")


def test_files_have_the_exact_numbers() -> None:
    """Check the numbers in the JSON file and the lines of the CSV file."""
    assert main() == 0
    report_path = next(Path("reports").glob("optimizer_*.json"))
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert len(report["rounds"]) == 4
    assert Decimal(report["end_value"]) == Decimal("9840.71283453098235")
    assert round(Decimal(report["profit_pct"]), 12) == Decimal("-1.592871654690")
    assert report["rounds_with_gain"] == 0
    assert report["average_test_pct"] == pytest.approx(-0.4005187, abs=1e-7)
    assert report["test_pct_deviation"] == pytest.approx(0.1411952, abs=1e-7)
    assert Decimal(report["current_end_value"]) == Decimal("9442.59323572037425")
    assert report["current_trades"] == 109
    assert round(Decimal(report["coin_change_pct"]), 6) == Decimal("-6.595355")
    assert report["recommended_pair"] == {"short_window": 30, "long_window": 100}

    rounds_path = report_path.with_name(report_path.stem + "_rounds.csv")
    lines = rounds_path.read_text(encoding="utf-8").splitlines()
    # One line for the column names and one for each round.
    assert len(lines) == 1 + 4
    assert lines[1].startswith("1,2025-11-04,2025-11-04,20,100,")


def test_missing_prices_give_error() -> None:
    """Check that the message says how to get the prices."""
    HISTORY_PATH.unlink()
    check_failed_command('Run "tradingbot download" first')


def test_too_short_period_gives_error() -> None:
    """Check that the message names the needed and the available days."""
    settings_path = Path("settings.toml")
    text = settings_path.read_text(encoding="utf-8")
    assert text.count('end = "2025-11-08"') == 1
    settings_path.write_text(
        text.replace('end = "2025-11-08"', 'end = "2025-11-04"'), encoding="utf-8"
    )
    check_failed_command("needs at least 4 days")


def test_ctrl_c_gives_a_message_for_the_optimizer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Check that the message names the optimizer."""

    def stop(*arguments: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "optimize", stop)
    check_failed_command("The optimizer was stopped before it was finished")
