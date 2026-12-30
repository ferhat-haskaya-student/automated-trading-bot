"""Tests for the engine together with the strategy, the risk rules, and the broker."""

import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from tradingbot.brokers.simulated import SimulatedBroker
from tradingbot.config import RiskSettings
from tradingbot.engine import Engine
from tradingbot.models import (
    Account,
    Bar,
    Fill,
    Instrument,
    OrderRecord,
    OrderStatus,
    Position,
    PositionState,
    Purpose,
    Side,
    Signal,
)
from tradingbot.recorders.memory import MemoryRecorder
from tradingbot.risk import RiskManager
from tradingbot.strategies.ma_crossover import MACrossover

SYMBOL = "BTC/USD"
INSTRUMENT = Instrument(SYMBOL, "alpaca", Decimal("0.001"), Decimal("0.000000001"))
MIDNIGHT = datetime(2025, 11, 1, tzinfo=UTC)
ENTRY_ID = "ma_crossover-BTC/USD-2025-11-01T00:03-entry-1"
EXIT_ID = "ma_crossover-BTC/USD-2025-11-01T00:06-exit-1"


class FakeFeed:
    """A feed that gives bars from a list."""

    def __init__(self, bar_list: list[Bar]) -> None:
        """Remember the bars."""
        self.instrument = INSTRUMENT
        self.bar_list = bar_list

    def bars(self) -> Iterator[Bar]:
        """Give the bars one by one."""
        return iter(self.bar_list)


class FakeBroker:
    """A broker that never trades and remembers which methods were called."""

    def __init__(self) -> None:
        """Start without any calls."""
        self.calls: list[str] = []

    def on_bar(self, bar: Bar) -> list[Fill]:
        """Remember the call and return no trades."""
        self.calls.append("on_bar")
        return []

    def get_account(self) -> Account:
        """Remember the call and return a fixed account."""
        self.calls.append("get_account")
        return Account(Decimal(10000), Decimal(10000))

    def get_position(self, symbol: str) -> Position:
        """Remember the call and return a flat position."""
        self.calls.append("get_position")
        return Position(symbol, PositionState.FLAT, Decimal(0), None, None)

    def submit_entry(self, symbol: str, amount: Decimal, order_id: str) -> None:
        """Remember the call."""
        self.calls.append("submit_entry")

    def submit_exit(self, symbol: str, order_id: str) -> None:
        """Remember the call."""
        self.calls.append("submit_exit")


def make_bars(prices: list[int | str], start: datetime) -> list[Bar]:
    """Turn prices into bars that are one minute apart. The price scale is 1000."""
    bars = []
    time = start
    for price in prices:
        whole_price = int(Decimal(price) * 1000)
        bars.append(
            Bar(SYMBOL, time, whole_price, whole_price, whole_price, whole_price, Decimal(1))
        )
        time += timedelta(minutes=1)
    return bars


def make_risk(max_position_pct: int) -> RiskSettings:
    """Create risk settings with a stop-loss that is far away."""
    return RiskSettings(
        max_position_pct=Decimal(max_position_pct),
        stop_loss_pct=Decimal(50),
        stop_limit_offset_pct=Decimal("0.5"),
        daily_loss_pct=Decimal(5),
    )


def run_engine(
    prices: list[int | str], start: datetime = MIDNIGHT, max_position_pct: int = 10
) -> MemoryRecorder:
    """Run the engine with the real parts and return the records."""
    risk = make_risk(max_position_pct)
    recorder = MemoryRecorder()
    engine = Engine(
        feed=FakeFeed(make_bars(prices, start)),
        strategy=MACrossover(2, 3),
        strategy_name="ma_crossover",
        risk_manager=RiskManager(INSTRUMENT, risk),
        broker=SimulatedBroker(INSTRUMENT, Decimal(10000), Decimal("0.25"), risk),
        recorder=recorder,
    )
    engine.run()
    return recorder


def get_signals(prices: list[int | str]) -> list[Signal]:
    """Return the signals of the strategy alone, without NONE."""
    strategy = MACrossover(2, 3)
    signals = []
    for bar in make_bars(prices, MIDNIGHT):
        signal = strategy.on_bar(bar)
        if signal is not Signal.NONE:
            signals.append(signal)
    return signals


def get_records_until(recorder: MemoryRecorder, last_time: datetime) -> list:
    """Return all orders, fills, and equity values up to a time."""
    orders = [order for order in recorder.orders if order.time <= last_time]
    fills = [fill for fill in recorder.fills if fill.time <= last_time]
    equities = [record for record in recorder.equities if record[0] <= last_time]
    return [orders, fills, equities]


def test_design_example_gives_the_expected_records() -> None:
    """Check every order, trade, and the final cash of the example from the design."""
    recorder = run_engine([10, 10, 10, 13, 15, 12, 9, 8])
    bought_amount = Decimal("76.923076923")
    sold_amount = Decimal("76.730769230")

    entry_time = MIDNIGHT + timedelta(minutes=3)
    exit_time = MIDNIGHT + timedelta(minutes=6)
    submitted = OrderStatus.SUBMITTED
    assert recorder.orders == [
        OrderRecord(
            ENTRY_ID, SYMBOL, entry_time, Side.BUY, Purpose.ENTRY, bought_amount, submitted, ""
        ),
        OrderRecord(
            EXIT_ID, SYMBOL, exit_time, Side.SELL, Purpose.EXIT, sold_amount, submitted, ""
        ),
    ]

    buy_time = MIDNIGHT + timedelta(minutes=4)
    sale_time = MIDNIGHT + timedelta(minutes=7)
    buy_fee = Decimal("0.192307693")
    sale_fee = Decimal("1.5346153846")
    assert recorder.fills == [
        Fill(
            ENTRY_ID,
            SYMBOL,
            buy_time,
            Side.BUY,
            Purpose.ENTRY,
            15_000,
            bought_amount,
            buy_fee,
            "BTC",
        ),
        Fill(
            EXIT_ID,
            SYMBOL,
            sale_time,
            Side.SELL,
            Purpose.EXIT,
            8_000,
            sold_amount,
            sale_fee,
            "USD",
        ),
    ]

    # No coins are left at the end, so the last equity is the final cash.
    assert len(recorder.equities) == 8
    assert recorder.equities[-1] == (sale_time, Decimal("9458.4653846104"))


def test_daily_loss_limit_blocks_the_second_buy(caplog: pytest.LogCaptureFixture) -> None:
    """Check that a buy after a large loss on the same day is recorded as blocked."""
    caplog.set_level(logging.INFO, logger="tradingbot")
    recorder = run_engine([10, 10, 10, 13, 12, 9, 9, 9, 13, 13], max_position_pct=100)
    assert [order.purpose for order in recorder.orders] == [
        Purpose.ENTRY,
        Purpose.EXIT,
        Purpose.ENTRY,
    ]
    blocked_order = recorder.orders[2]
    assert blocked_order.status is OrderStatus.BLOCKED
    assert "daily loss limit" in blocked_order.reason
    assert len(recorder.fills) == 2

    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.INFO
    assert blocked_order.order_id in caplog.messages[0]
    assert blocked_order.reason in caplog.messages[0]


def test_daily_loss_limit_starts_again_on_the_next_day() -> None:
    """Check that the same second buy is allowed when it comes after midnight."""
    start = datetime(2025, 11, 1, 23, 52, tzinfo=UTC)
    recorder = run_engine([10, 10, 10, 13, 12, 9, 9, 9, 13, 13], start, max_position_pct=100)
    second_buy = recorder.orders[2]
    assert second_buy.time == datetime(2025, 11, 2, tzinfo=UTC)
    assert second_buy.purpose is Purpose.ENTRY
    assert second_buy.status is OrderStatus.SUBMITTED
    assert second_buy.reason == ""
    assert len(recorder.fills) == 3


def test_later_prices_do_not_change_earlier_records() -> None:
    """Check that the engine never uses prices from the future."""
    same_prices = [10, 10, 10, 13, 15, 12, 9]
    first_recorder = run_engine(same_prices + [8, 20, 5])
    second_recorder = run_engine(same_prices + [30, 9, 40])

    last_same_time = MIDNIGHT + timedelta(minutes=6)
    first_records = get_records_until(first_recorder, last_same_time)
    assert first_records == get_records_until(second_recorder, last_same_time)
    # The compared part must contain trading, and the rest must be different.
    assert [len(records) for records in first_records] == [2, 1, 7]
    assert first_recorder.fills != second_recorder.fills


def test_second_buy_signal_with_an_open_position_is_ignored() -> None:
    """Check that the bot does not buy twice."""
    prices = [10, 10, 10, 13, 13, 13, 14, 14]
    assert get_signals(prices) == [Signal.BUY, Signal.BUY]
    recorder = run_engine(prices)
    assert [order.order_id for order in recorder.orders] == [ENTRY_ID]
    assert len(recorder.fills) == 1


def test_sell_signal_without_a_position_is_ignored() -> None:
    """Check that nothing is sold when there are no coins."""
    prices = [10, 10, 10, 7, 7]
    assert get_signals(prices) == [Signal.SELL]
    recorder = run_engine(prices)
    assert recorder.orders == []
    assert recorder.fills == []


# The stop price is 6.5 and the limit price is 6.4675. At 6.5 the coins are sold at once,
# and at 5 the sale is still waiting for the next bar when the SELL signal comes.
@pytest.mark.parametrize("low_price", ["6.5", "5"])
def test_sell_signal_after_a_stop_loss_sale_is_ignored(low_price: str) -> None:
    """Check that coins are not sold again after the stop-loss."""
    prices = [10, 10, 10, 13, 13, low_price, low_price]
    assert get_signals(prices) == [Signal.BUY, Signal.SELL]
    recorder = run_engine(prices)
    assert [order.order_id for order in recorder.orders] == [ENTRY_ID]
    assert [fill.purpose for fill in recorder.fills] == [Purpose.ENTRY, Purpose.STOP]


def test_two_runs_give_the_same_records() -> None:
    """Check that the result depends only on the prices."""
    prices = [10, 10, 10, 13, 15, 12, 9, 8]
    first_recorder = run_engine(prices)
    second_recorder = run_engine(prices)
    assert first_recorder.orders == second_recorder.orders
    assert first_recorder.fills == second_recorder.fills
    assert first_recorder.equities == second_recorder.equities


def test_account_is_read_before_the_bar_and_before_an_entry() -> None:
    """Check the order of the broker calls on the first bar and on the bar of the buy."""
    broker = FakeBroker()
    engine = Engine(
        feed=FakeFeed(make_bars([10, 10, 10, 13], MIDNIGHT)),
        strategy=MACrossover(2, 3),
        strategy_name="ma_crossover",
        risk_manager=RiskManager(INSTRUMENT, make_risk(10)),
        broker=broker,
        recorder=MemoryRecorder(),
    )
    engine.run()
    # The equity at the start of the day is read before the broker gets the first bar.
    assert broker.calls[:2] == ["get_account", "on_bar"]
    # The last bar gives the BUY signal. The account is read again at the end for the equity.
    assert broker.calls[-5:] == [
        "on_bar",
        "get_position",
        "get_account",
        "submit_entry",
        "get_account",
    ]
