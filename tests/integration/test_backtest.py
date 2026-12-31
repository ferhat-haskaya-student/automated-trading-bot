"""Tests for a complete backtest, from the price file to the database."""

import json
import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from tradingbot.backtest import run_backtest
from tradingbot.config import Settings, load_settings
from tradingbot.engine import Engine
from tradingbot.models import Bar, Instrument
from tradingbot.report import create_report, find_trades, read_run_data
from tradingbot.storage import calculate_file_hash, get_history_path, save_bars

EXAMPLE_PATH = Path(__file__).parents[2] / "settings.example.toml"
SYMBOL = "BTC/USD"
BUY_ID = "ma_crossover-BTC/USD-2025-11-01T00:03-entry-1"
SALE_ID = "ma_crossover-BTC/USD-2025-11-01T00:06-exit-1"


@pytest.fixture
def settings() -> Settings:
    """Change the example settings to the values of the design example."""
    example = load_settings(EXAMPLE_PATH)
    return replace(
        example,
        strategy=replace(example.strategy, short_window=2, long_window=3),
        risk=replace(example.risk, stop_loss_pct=Decimal(50)),
        backtest=replace(example.backtest, start=date(2025, 11, 1), end=date(2025, 11, 2)),
    )


@pytest.fixture
def history_path(tmp_path: Path) -> Path:
    """Save the bars of the design example and return the path of the file."""
    instrument = Instrument(SYMBOL, "alpaca", Decimal("0.001"), Decimal("0.000000001"))
    bars = []
    time = datetime(2025, 11, 1, tzinfo=UTC)
    for price in [10, 10, 10, 13, 15, 12, 9, 8]:
        whole_price = price * 1000
        bars.append(
            Bar(SYMBOL, time, whole_price, whole_price, whole_price, whole_price, Decimal(1))
        )
        time += timedelta(minutes=1)
    path = get_history_path(tmp_path, "alpaca", SYMBOL, "1Min")
    save_bars(path, instrument, "1Min", bars)
    return path


def read_rows(path: Path, query: str) -> list[tuple]:
    """Read rows from the database with a new connection."""
    connection = sqlite3.connect(path)
    try:
        return connection.execute(query).fetchall()
    finally:
        connection.close()


def test_design_example_is_saved(tmp_path: Path, settings: Settings, history_path: Path) -> None:
    """Check the orders, the trades, and the final equity in the database."""
    database_path = tmp_path / "runs.db"
    assert run_backtest(settings, tmp_path, database_path) == 1

    orders = read_rows(database_path, "SELECT order_id, amount, status FROM orders ORDER BY time")
    assert orders == [
        (BUY_ID, "76.923076923", "submitted"),
        (SALE_ID, "76.730769230", "submitted"),
    ]

    fills = read_rows(
        database_path, "SELECT order_id, time, price, amount, fee_asset FROM fills ORDER BY time"
    )
    assert fills == [
        (BUY_ID, "2025-11-01T00:04:00+00:00", "15", "76.923076923", "BTC"),
        (SALE_ID, "2025-11-01T00:07:00+00:00", "8", "76.730769230", "USD"),
    ]
    # The fees can have zeros at the end, so they are compared as numbers.
    fees = read_rows(database_path, "SELECT fee FROM fills ORDER BY time")
    assert [Decimal(row[0]) for row in fees] == [Decimal("0.192307693"), Decimal("1.5346153846")]

    equity_rows = read_rows(database_path, "SELECT time, equity FROM equity")
    assert len(equity_rows) == 1
    assert equity_rows[0][0] == "2025-11-01T00:07:00+00:00"
    assert Decimal(equity_rows[0][1]) == Decimal("9458.4653846104")


def test_run_details_are_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: Settings, history_path: Path
) -> None:
    """Check the settings, the hash of the prices, and the commit."""
    monkeypatch.setenv("GIT_COMMIT", "abc123")
    database_path = tmp_path / "runs.db"
    run_backtest(settings, tmp_path, database_path)
    rows = read_rows(
        database_path, "SELECT mode, strategy, bar_size, data_hash, git_commit FROM runs"
    )
    file_hash = calculate_file_hash(history_path)
    assert rows == [("backtest", "ma_crossover", "1Min", file_hash, "abc123")]

    saved_settings = json.loads(read_rows(database_path, "SELECT settings FROM runs")[0][0])
    assert saved_settings["strategy"] == {
        "name": "ma_crossover",
        "short_window": 2,
        "long_window": 3,
    }
    assert saved_settings["fees"] == {"alpaca": "0.25"}
    assert saved_settings["backtest"] == {
        "initial_cash": "10000",
        "start": "2025-11-01",
        "end": "2025-11-02",
    }


def test_two_backtests_give_the_same_result(
    tmp_path: Path, settings: Settings, history_path: Path
) -> None:
    """Check that only the run ID is different."""
    database_path = tmp_path / "runs.db"
    assert run_backtest(settings, tmp_path, database_path) == 1
    assert run_backtest(settings, tmp_path, database_path) == 2

    columns = "order_id, time, side, purpose, price, amount, fee, fee_asset"
    fills_query = f"SELECT {columns} FROM fills WHERE run_id = "
    first_fills = read_rows(database_path, fills_query + "1")
    assert len(first_fills) == 2
    assert first_fills == read_rows(database_path, fills_query + "2")

    equity_query = "SELECT time, equity FROM equity WHERE run_id = "
    first_equity = read_rows(database_path, equity_query + "1")
    assert len(first_equity) == 1
    assert first_equity == read_rows(database_path, equity_query + "2")


def test_error_closes_the_database_and_saves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: Settings, history_path: Path
) -> None:
    """Check that an error in the middle of a run leaves a clean database."""

    def fail(engine: Engine) -> None:
        raise RuntimeError("stopped")

    monkeypatch.setattr(Engine, "run", fail)
    database_path = tmp_path / "runs.db"
    with pytest.raises(RuntimeError, match="stopped"):
        run_backtest(settings, tmp_path, database_path)
    # SQLite removes its second file only when the database is closed.
    assert not (tmp_path / "runs.db-wal").exists()
    assert read_rows(database_path, "SELECT * FROM runs") == []


def test_report_of_the_design_example(
    tmp_path: Path, settings: Settings, history_path: Path
) -> None:
    """Check the exact numbers of the report for the example from the design."""
    database_path = tmp_path / "runs.db"
    run_id = run_backtest(settings, tmp_path, database_path)
    run_data = read_run_data(database_path, tmp_path, run_id)
    trades = find_trades(run_data.fills)
    assert [trade.result for trade in trades] == [Decimal("-541.5346153896")]

    report = create_report(run_data, trades)
    assert report.finished_trades == 1
    assert report.profitable_trades == 0
    assert report.largest_loss == Decimal("541.5346153896")
    assert report.fees == Decimal("4.4192307796")
    assert report.largest_drop_pct == Decimal("5.415346153896")
    assert report.coin_change_pct == Decimal(-20)
    assert report.profit == Decimal("-541.5346153896")
