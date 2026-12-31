"""Tests for saving runs in a SQLite database."""

import sqlite3
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from tradingbot.models import Fill, Instrument, OrderRecord, OrderStatus, Purpose, Side
from tradingbot.recorders.sqlite import SqliteRecorder
from tradingbot.storage import StorageError

BITCOIN = Instrument("BTC/USD", "alpaca", Decimal("0.001"), Decimal("0.000000001"))
BAR_TIME = datetime(2025, 11, 1, 0, 3, tzinfo=UTC)
TIME_TEXT = "2025-11-01T00:03:00+00:00"


def start_run(recorder: SqliteRecorder) -> int:
    """Start a run with made-up details."""
    return recorder.start_run("backtest", "ma_crossover", "1Min", "{}", "hash1", "commit1")


def make_order(order_id: str) -> OrderRecord:
    """Create a blocked order with a very small amount."""
    return OrderRecord(
        order_id=order_id,
        symbol="BTC/USD",
        time=BAR_TIME,
        side=Side.BUY,
        purpose=Purpose.ENTRY,
        amount=Decimal("0.000000001"),
        status=OrderStatus.BLOCKED,
        reason="too much",
    )


def make_fill(order_id: str) -> Fill:
    """Create a trade with a whole-number price and a long fee."""
    return Fill(
        order_id=order_id,
        symbol="BTC/USD",
        time=BAR_TIME,
        side=Side.SELL,
        purpose=Purpose.STOP,
        price=48231971,
        amount=Decimal("0.020733135"),
        fee=Decimal("2.4068428125"),
        fee_asset="USD",
    )


def read_rows(path: Path, query: str) -> list[tuple]:
    """Read rows from the database with a new connection."""
    connection = sqlite3.connect(path)
    try:
        return connection.execute(query).fetchall()
    finally:
        connection.close()


def test_exact_values_come_back(tmp_path: Path) -> None:
    """Check every column of an order, a trade, and an equity value."""
    path = tmp_path / "new" / "runs.db"
    recorder = SqliteRecorder(path, BITCOIN)
    start_run(recorder)
    recorder.record_order(make_order("order-1"))
    recorder.record_fill(make_fill("order-2"))
    recorder.record_equity(BAR_TIME, Decimal("9960.3302821875"))
    recorder.end_run()
    recorder.close()
    assert read_rows(path, "SELECT * FROM orders") == [
        (1, "order-1", TIME_TEXT, "buy", "entry", "0.000000001", "blocked", "too much")
    ]
    assert read_rows(path, "SELECT * FROM fills") == [
        (
            1,
            "order-2",
            TIME_TEXT,
            "sell",
            "stop",
            "48231.971",
            "0.020733135",
            "2.4068428125",
            "USD",
        )
    ]
    assert read_rows(path, "SELECT * FROM equity") == [(1, TIME_TEXT, "9960.3302821875")]


def test_run_details_and_wal_mode_are_saved(tmp_path: Path) -> None:
    """Check the details of a run, its times, and the mode of the database."""
    path = tmp_path / "runs.db"
    recorder = SqliteRecorder(path, BITCOIN)
    start_run(recorder)
    recorder.end_run()
    recorder.close()
    row = read_rows(path, "SELECT * FROM runs")[0]
    assert row[:8] == (1, "backtest", "ma_crossover", "BTC/USD", "1Min", "{}", "hash1", "commit1")
    started_at = datetime.fromisoformat(row[8])
    ended_at = datetime.fromisoformat(row[9])
    assert started_at.tzinfo == UTC
    assert started_at <= ended_at
    assert read_rows(path, "PRAGMA journal_mode") == [("wal",)]


def test_one_equity_value_per_hour_and_the_last_one(tmp_path: Path) -> None:
    """Check that the last value of every hour is saved with its own time."""
    path = tmp_path / "runs.db"
    recorder = SqliteRecorder(path, BITCOIN)
    start_run(recorder)
    # The third and the fourth time have the same hour, but on different days.
    times = [
        datetime(2025, 11, 1, 22, 58, tzinfo=UTC),
        datetime(2025, 11, 1, 22, 59, tzinfo=UTC),
        datetime(2025, 11, 1, 23, 0, tzinfo=UTC),
        datetime(2025, 11, 2, 23, 30, tzinfo=UTC),
        datetime(2025, 11, 3, 0, 0, tzinfo=UTC),
        datetime(2025, 11, 3, 0, 1, tzinfo=UTC),
    ]
    for number, time in enumerate(times):
        recorder.record_equity(time, Decimal(number))
    recorder.end_run()
    recorder.close()
    assert read_rows(path, "SELECT time, equity FROM equity ORDER BY time") == [
        ("2025-11-01T22:59:00+00:00", "1"),
        ("2025-11-01T23:00:00+00:00", "2"),
        ("2025-11-02T23:30:00+00:00", "3"),
        ("2025-11-03T00:01:00+00:00", "5"),
    ]


def test_two_runs_do_not_mix(tmp_path: Path) -> None:
    """Check that the same order and time can be saved once in each run."""
    path = tmp_path / "runs.db"
    for expected_id in [1, 2]:
        recorder = SqliteRecorder(path, BITCOIN)
        assert start_run(recorder) == expected_id
        recorder.record_order(make_order("order-1"))
        recorder.record_fill(make_fill("order-1"))
        recorder.record_equity(BAR_TIME, Decimal(expected_id))
        recorder.end_run()
        recorder.close()
    assert read_rows(path, "SELECT run_id, order_id FROM orders") == [
        (1, "order-1"),
        (2, "order-1"),
    ]
    assert read_rows(path, "SELECT run_id, order_id FROM fills") == [
        (1, "order-1"),
        (2, "order-1"),
    ]
    assert read_rows(path, "SELECT run_id, equity FROM equity") == [(1, "1"), (2, "2")]


def test_nothing_is_saved_without_the_end_of_the_run(tmp_path: Path) -> None:
    """Check that a stopped run leaves nothing, also while it is still open."""
    path = tmp_path / "runs.db"
    recorder = SqliteRecorder(path, BITCOIN)
    start_run(recorder)
    recorder.record_order(make_order("order-1"))
    recorder.record_fill(make_fill("order-1"))
    recorder.record_equity(BAR_TIME, Decimal(1))
    recorder.record_equity(datetime(2025, 11, 1, 1, 0, tzinfo=UTC), Decimal(2))
    assert read_rows(path, "SELECT * FROM runs") == []
    recorder.close()
    for table in ["runs", "orders", "fills", "equity"]:
        assert read_rows(path, f"SELECT * FROM {table}") == []


def test_broken_database_file_gives_error(tmp_path: Path) -> None:
    """Check that a file with other content is reported and not changed."""
    path = tmp_path / "runs.db"
    path.write_text("this is not a database " * 100)
    old_content = path.read_bytes()
    with pytest.raises(StorageError, match="Could not use the database"):
        SqliteRecorder(path, BITCOIN)
    assert path.read_bytes() == old_content


def test_same_order_twice_gives_error(tmp_path: Path) -> None:
    """Check that an error while saving becomes a StorageError."""
    recorder = SqliteRecorder(tmp_path / "runs.db", BITCOIN)
    start_run(recorder)
    recorder.record_order(make_order("order-1"))
    with pytest.raises(StorageError, match="Could not use the database"):
        recorder.record_order(make_order("order-1"))
    recorder.close()
