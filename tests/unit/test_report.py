"""Tests for the backtest report, with small made-up runs."""

import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from tradingbot.backtest import settings_to_json
from tradingbot.config import load_settings
from tradingbot.models import Bar, Fill, Instrument, OrderRecord, OrderStatus, Purpose, Side
from tradingbot.recorders.sqlite import SqliteRecorder
from tradingbot.report import (
    BacktestReport,
    create_report,
    find_trades,
    format_report,
    read_run_data,
    save_report,
)
from tradingbot.storage import StorageError, get_history_path, save_bars

EXAMPLE_PATH = Path(__file__).parents[2] / "settings.example.toml"
BITCOIN = Instrument("BTC/USD", "alpaca", Decimal("0.001"), Decimal("0.000000001"))
START_TIME = datetime(2025, 11, 1, tzinfo=UTC)


def make_buy(number: int, hour: int) -> Fill:
    """Buy 10 coins at 100, with a fee of 0.025 coins."""
    return Fill(
        order_id=f"test-entry-{number}",
        symbol="BTC/USD",
        time=START_TIME + timedelta(hours=hour),
        side=Side.BUY,
        purpose=Purpose.ENTRY,
        price=100_000,
        amount=Decimal(10),
        fee=Decimal("0.025"),
        fee_asset="BTC",
    )


def make_sale(number: int, hour: int, price: int, purpose: Purpose = Purpose.EXIT) -> Fill:
    """Sell 9.975 coins at a whole price, with a fee of 0.25 percent."""
    return Fill(
        order_id=f"test-{purpose.value}-{number}",
        symbol="BTC/USD",
        time=START_TIME + timedelta(hours=hour),
        side=Side.SELL,
        purpose=purpose,
        price=price * 1000,
        amount=Decimal("9.975"),
        fee=price * Decimal("9.975") * Decimal("0.0025"),
        fee_asset="USD",
    )


def make_blocked_buy(number: int) -> OrderRecord:
    """Create a buy that the risk rules did not allow."""
    return OrderRecord(
        order_id=f"test-entry-{number}",
        symbol="BTC/USD",
        time=START_TIME,
        side=Side.BUY,
        purpose=Purpose.ENTRY,
        amount=Decimal(10),
        status=OrderStatus.BLOCKED,
        reason="too much",
    )


def save_prices(data_folder: Path) -> None:
    """Save three bars, where only the first two are inside the dates of the run."""
    bars = [
        Bar("BTC/USD", START_TIME, 100_000, 100_000, 90_000, 90_000, Decimal(1)),
        Bar(
            "BTC/USD",
            datetime(2025, 11, 2, 23, tzinfo=UTC),
            90_000,
            125_000,
            90_000,
            125_000,
            Decimal(1),
        ),
        Bar("BTC/USD", datetime(2025, 11, 3, tzinfo=UTC), 1, 1, 1, 1, Decimal(1)),
    ]
    save_bars(get_history_path(data_folder, "alpaca", "BTC/USD", "1Min"), BITCOIN, "1Min", bars)


def save_run(
    folder: Path, fills: list[Fill], equities: list[str], orders: list[OrderRecord]
) -> None:
    """Save the prices and one run that starts with 10000 USD."""
    save_prices(folder)
    settings = load_settings(EXAMPLE_PATH)
    dates = replace(settings.backtest, start=date(2025, 11, 1), end=date(2025, 11, 3))
    settings_text = settings_to_json(replace(settings, backtest=dates))
    recorder = SqliteRecorder(folder / "trades.db", BITCOIN)
    recorder.start_run("backtest", "ma_crossover", "1Min", settings_text, "hash1", "commit1")
    for order in orders:
        recorder.record_order(order)
    for fill in fills:
        recorder.record_fill(fill)
    for hour, equity in enumerate(equities):
        recorder.record_equity(START_TIME + timedelta(hours=hour), Decimal(equity))
    recorder.end_run()
    recorder.close()


def make_report(
    folder: Path, fills: list[Fill], equities: list[str], orders: list[OrderRecord] | None = None
) -> BacktestReport:
    """Save a run and return its report."""
    save_run(folder, fills, equities, orders or [])
    run_data = read_run_data(folder / "trades.db", folder, 1)
    return create_report(run_data, find_trades(run_data.fills))


def test_winning_and_losing_trade(tmp_path: Path) -> None:
    """Check all numbers for one trade with a profit and one with a loss."""
    fills = [make_buy(1, 0), make_sale(1, 1, 110), make_buy(2, 2), make_sale(2, 3, 90)]
    report = make_report(tmp_path, fills, ["9997.5", "10094.506875", "10092", "9990.0125"])
    assert report == BacktestReport(
        run_id=1,
        coin="BTC/USD",
        strategy="ma_crossover",
        short_window=10,
        long_window=30,
        bar_size="1Min",
        first_bar_time=START_TIME,
        last_bar_time=datetime(2025, 11, 2, 23, tzinfo=UTC),
        start_value=Decimal(10000),
        end_value=Decimal("9990.0125"),
        profit=Decimal("-9.9875"),
        profit_pct=Decimal("-0.099875"),
        coin_change_pct=Decimal(25),
        finished_trades=2,
        profitable_trades=1,
        stop_loss_sales=0,
        blocked_buys=0,
        largest_loss=Decimal("104.494375"),
        # The highest value was 10094.506875, and the last value is 104.494375 below it.
        largest_drop_pct=Decimal("104.494375") / Decimal("10094.506875") * 100,
        # The coin fees are worth 2.5 USD each, and the sales cost 2.743125 and 2.244375 USD.
        fees=Decimal("9.9875"),
        has_open_position=False,
    )


@pytest.mark.parametrize(
    ("equities", "expected_drop"),
    [
        (["12000", "9000", "13000", "11700"], "25"),
        # The start value of 10000 counts as the first value.
        (["9000", "9500"], "10"),
        (["10000", "10500"], "0"),
    ],
)
def test_largest_drop_uses_the_highest_value_so_far(
    tmp_path: Path, equities: list[str], expected_drop: str
) -> None:
    """Check the drop after a new high, below the start value, and without any fall."""
    assert make_report(tmp_path, [], equities).largest_drop_pct == Decimal(expected_drop)


def test_stop_loss_sale_on_the_bar_of_the_buy(tmp_path: Path) -> None:
    """Check that a buy and its stop sale at the same time are one trade."""
    fills = [make_buy(1, 0), make_sale(1, 0, 96, Purpose.STOP), make_buy(2, 1), make_sale(2, 2, 90)]
    report = make_report(tmp_path, fills, ["9000"])
    assert report.finished_trades == 2
    assert report.stop_loss_sales == 1
    assert report.largest_loss == Decimal("104.494375")


def test_blocked_buy_is_counted_but_is_not_a_trade(tmp_path: Path) -> None:
    """Check that trades are counted from the fills and not from the orders."""
    report = make_report(tmp_path, [], ["10000"], [make_blocked_buy(1), make_blocked_buy(2)])
    assert report.blocked_buys == 2
    assert report.finished_trades == 0


def test_open_position_is_not_a_finished_trade(tmp_path: Path) -> None:
    """Check a run that ends while coins are still held."""
    fills = [make_buy(1, 0), make_sale(1, 1, 110), make_buy(2, 2)]
    report = make_report(tmp_path, fills, ["10092.006875"])
    assert report.has_open_position
    assert report.finished_trades == 1
    assert report.largest_loss == 0
    # The fee of the open buy was already paid.
    assert report.fees == Decimal("7.743125")
    assert "Open position:      yes" in format_report(report)


def test_run_without_trades(tmp_path: Path) -> None:
    """Check that the report and both files are correct without any trade."""
    report = make_report(tmp_path, [], ["10000"])
    assert report.end_value == 10000
    assert report.profit == 0
    assert report.finished_trades == 0
    assert report.profitable_trades == 0
    assert report.largest_loss == 0
    assert report.fees == 0
    assert not report.has_open_position
    assert "Fees:               0.00 USD" in format_report(report)

    report_path, trades_path = save_report(report, [], tmp_path / "reports")
    assert json.loads(report_path.read_text(encoding="utf-8"))["finished_trades"] == 0
    lines = trades_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("buy_order_id,buy_time,buy_price")


def test_files_keep_exact_numbers(tmp_path: Path) -> None:
    """Check the names of the files and the numbers inside them."""
    save_run(tmp_path, [make_buy(1, 0), make_sale(1, 1, 110)], ["10094.506875"], [])
    run_data = read_run_data(tmp_path / "trades.db", tmp_path, 1)
    trades = find_trades(run_data.fills)
    report_path, trades_path = save_report(create_report(run_data, trades), trades, tmp_path)
    assert report_path == tmp_path / "run_1.json"
    assert trades_path == tmp_path / "run_1_trades.csv"

    saved_report = json.loads(report_path.read_text(encoding="utf-8"))
    assert saved_report["end_value"] == "10094.506875"
    assert saved_report["first_bar_time"] == "2025-11-01T00:00:00+00:00"
    trade_line = trades_path.read_text(encoding="utf-8").splitlines()[1]
    assert trade_line.startswith("test-entry-1,2025-11-01T00:00:00+00:00,100,10,0.025,BTC,")
    assert Decimal(trade_line.split(",")[-1]) == Decimal("94.506875")


def test_unknown_run_gives_error(tmp_path: Path) -> None:
    """Check that a missing run and a missing database are reported."""
    with pytest.raises(StorageError, match="Database not found"):
        read_run_data(tmp_path / "trades.db", tmp_path, 1)
    assert list(tmp_path.iterdir()) == []
    save_run(tmp_path, [], ["10000"], [])
    with pytest.raises(StorageError, match="There is no run 2"):
        read_run_data(tmp_path / "trades.db", tmp_path, 2)
