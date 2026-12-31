"""Tests for the complete backtest command, with the sample prices."""

import json
import logging
import runpy
import shutil
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest

from tradingbot import cli
from tradingbot.cli import main
from tradingbot.storage import read_bars

SAMPLE_FOLDER = Path(__file__).parents[2] / "sample_data"
SAMPLE_PRICES = SAMPLE_FOLDER / "SAMPLE-USD_1Min.parquet"
HISTORY_PATH = Path("data/history/alpaca/SAMPLE-USD_1Min.parquet")

# These numbers must only change when the sample or the trading rules are changed on purpose.
EXPECTED_REPORT = {
    "run_id": 1,
    "coin": "SAMPLE/USD",
    "strategy": "ma_crossover",
    "short_window": 10,
    "long_window": 30,
    "bar_size": "1Min",
    "first_bar_time": "2025-11-01T00:00:00+00:00",
    "last_bar_time": "2025-11-07T23:59:00+00:00",
    "start_value": "10000",
    "end_value": "9095.743569143615000",
    "profit": "-904.256430856385000",
    "profit_pct": "-9.0425643085638500",
    "coin_change_pct": "-2.9288300",
    "finished_trades": 188,
    "profitable_trades": 7,
    "stop_loss_sales": 1,
    "blocked_buys": 0,
    "largest_loss": "37.910195765332300",
    "largest_drop_pct": "9.0425643085638500",
    "fees": "897.145199274565000",
    "has_open_position": False,
}


@pytest.fixture(autouse=True)
def project_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Prepare a folder with the sample settings and prices, but without API keys."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["tradingbot", "backtest"])
    for name in ["ALPACA_API_KEY", "ALPACA_SECRET_KEY"]:
        monkeypatch.delenv(name, raising=False)
    shutil.copy(SAMPLE_FOLDER / "sample_settings.toml", "settings.toml")
    HISTORY_PATH.parent.mkdir(parents=True)
    shutil.copy(SAMPLE_PRICES, HISTORY_PATH)
    yield
    close_log_files()


def close_log_files() -> None:
    """Close the log file, because Windows cannot delete open files."""
    logger = logging.getLogger("tradingbot")
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.setLevel(logging.NOTSET)


def read_log() -> str:
    """Return the text of all log files."""
    text = ""
    for log_path in sorted(Path("data/logs").glob("*.log")):
        text += log_path.read_text(encoding="utf-8")
    return text


def check_failed_command(expected_text: str) -> None:
    """Run the command and check for exit code 1 and one clear line in the log."""
    assert main() == 1
    log_lines = read_log().splitlines()
    assert len(log_lines) == 1
    assert expected_text in log_lines[0]
    assert not Path("reports").exists()


def test_backtest_prints_the_report(capsys: pytest.CaptureFixture[str]) -> None:
    """Check the exit code and the complete text."""
    assert main() == 0
    assert capsys.readouterr().out.splitlines() == [
        "Backtest finished",
        "Run:                1",
        "Coin:               SAMPLE/USD",
        "Strategy:           ma_crossover (windows 10 and 30)",
        "Bar size:           1Min",
        "First bar:          2025-11-01 00:00 UTC",
        "Last bar:           2025-11-07 23:59 UTC",
        "Start value:        10,000.00 USD",
        "End value:          9,095.74 USD",
        "Profit or loss:     -904.26 USD (-9.04%)",
        "Coin price change:  -2.93%",
        "Finished trades:    188",
        "Trades with profit: 7",
        "Stop-loss sales:    1",
        "Blocked buys:       0",
        "Largest trade loss: 37.91 USD",
        "Largest drop:       9.04%",
        "Fees:               897.15 USD",
        "Open position:      no",
        f"Report file:        {Path('reports/run_1.json')}",
        f"Trades file:        {Path('reports/run_1_trades.csv')}",
    ]


def test_two_backtests_save_the_same_numbers() -> None:
    """Check both files, and that a second run changes only the run ID."""
    assert main() == 0
    assert main() == 0
    first_report = json.loads(Path("reports/run_1.json").read_text(encoding="utf-8"))
    second_report = json.loads(Path("reports/run_2.json").read_text(encoding="utf-8"))
    assert first_report == EXPECTED_REPORT
    assert second_report == EXPECTED_REPORT | {"run_id": 2}

    first_trades = Path("reports/run_1_trades.csv").read_text(encoding="utf-8")
    assert first_trades == Path("reports/run_2_trades.csv").read_text(encoding="utf-8")
    # One line for the column names and one for each trade.
    assert len(first_trades.splitlines()) == 1 + 188


@pytest.mark.parametrize(
    ("bar_size", "finished_trades", "stop_loss_sales", "end_value"),
    [
        ("15Min", 12, None, "9953.145875287463025"),
        ("1Hour", 2, 1, "9900.918554987245875"),
    ],
)
def test_longer_bars_are_built_from_the_same_file(
    bar_size: str, finished_trades: int, stop_loss_sales: int | None, end_value: str
) -> None:
    """Check the report when the strategy trades on longer bars."""
    text = Path("settings.toml").read_text(encoding="utf-8")
    assert text.count('bar_size = "1Min"') == 1
    text = text.replace('bar_size = "1Min"', f'bar_size = "{bar_size}"')
    Path("settings.toml").write_text(text, encoding="utf-8")
    assert main() == 0
    report = json.loads(Path("reports/run_1.json").read_text(encoding="utf-8"))
    assert report["bar_size"] == bar_size
    assert report["finished_trades"] == finished_trades
    assert Decimal(report["end_value"]) == Decimal(end_value)
    if stop_loss_sales is not None:
        assert report["stop_loss_sales"] == stop_loss_sales


def test_missing_settings_give_error() -> None:
    """Check that the message says which file to copy."""
    Path("settings.toml").unlink()
    check_failed_command("Copy settings.example.toml to settings.toml")


def test_missing_prices_give_error() -> None:
    """Check that the message says how to get the prices."""
    HISTORY_PATH.unlink()
    check_failed_command('Run "tradingbot download" first')


def test_ctrl_c_gives_a_message_for_the_backtest(monkeypatch: pytest.MonkeyPatch) -> None:
    """Check that the message names the command that was stopped."""

    def stop(*arguments: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "run_backtest", stop)
    check_failed_command("The backtest was stopped before it was finished")


def test_sample_prices_are_valid_and_match_the_script() -> None:
    """Check every bar of the sample, and that the script creates the same bars again."""
    bars = list(read_bars(SAMPLE_PRICES))
    assert len(bars) == 7 * 24 * 60
    for bar in bars:
        assert 0 < bar.low <= min(bar.open, bar.close)
        assert bar.high >= max(bar.open, bar.close)
        assert bar.volume >= 0
    # run_path only loads the functions here, because the script is not the main program.
    script = runpy.run_path(str(SAMPLE_FOLDER / "create_sample.py"))
    assert script["create_bars"]() == bars
