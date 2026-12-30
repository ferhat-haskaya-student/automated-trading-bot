"""The engine that connects the strategy, the risk rules, and the broker."""

import logging
from datetime import date
from decimal import Decimal

from tradingbot.brokers.base import Broker
from tradingbot.feeds.base import PriceFeed
from tradingbot.models import (
    Bar,
    OrderRecord,
    OrderStatus,
    Position,
    PositionState,
    Purpose,
    Side,
    Signal,
)
from tradingbot.numbers import int_to_price
from tradingbot.recorders.base import Recorder
from tradingbot.risk import RiskManager
from tradingbot.strategies.base import Strategy

logger = logging.getLogger(__name__)


class Engine:
    """Give every bar to the broker and the strategy, and send the orders."""

    # The engine only knows the Protocols of the feed, the strategy, the broker, and the recorder.
    # It does not know if the prices are old or new, or if the broker is simulated. So a backtest
    # runs exactly the same code as paper trading, and its result says something about it.

    def __init__(
        self,
        feed: PriceFeed,
        strategy: Strategy,
        strategy_name: str,
        risk_manager: RiskManager,
        broker: Broker,
        recorder: Recorder,
    ) -> None:
        """Remember all parts that work together."""
        self.feed = feed
        self.strategy = strategy
        self.strategy_name = strategy_name
        self.risk_manager = risk_manager
        self.broker = broker
        self.recorder = recorder
        # Both values are set on the first bar.
        self.current_day: date | None = None
        self.day_start_equity = Decimal(0)

    def run(self) -> None:
        """Process all bars of the feed."""
        for bar in self.feed.bars():
            self.process_bar(bar)

    def process_bar(self, bar: Bar) -> None:
        """Do all steps for one bar in a fixed order."""
        # The new day comes first, so a loss on its first bar already counts for the new day.
        self.check_new_day(bar)
        self.update_broker(bar)
        signal = self.strategy.on_bar(bar)
        self.handle_signal(signal, bar)
        self.recorder.record_equity(bar.time, self.broker.get_account().equity)

    def check_new_day(self, bar: Bar) -> None:
        """Remember the equity when a new UTC day begins."""
        # The time of a bar is always in UTC.
        bar_day = bar.time.date()
        if bar_day != self.current_day:
            self.current_day = bar_day
            self.day_start_equity = self.broker.get_account().equity

    def update_broker(self, bar: Bar) -> None:
        """Give the bar to the broker and record the trades."""
        for fill in self.broker.on_bar(bar):
            self.recorder.record_fill(fill)

    def handle_signal(self, signal: Signal, bar: Bar) -> None:
        """Send an order if the signal fits the position."""
        position = self.broker.get_position(bar.symbol)
        if signal is Signal.SELL and position.state is PositionState.OPEN:
            self.send_exit(bar, position)
        if signal is Signal.BUY and position.state is PositionState.FLAT:
            self.try_entry(bar, position)

    def send_exit(self, bar: Bar, position: Position) -> None:
        """Order to sell the whole position."""
        order = self.create_order(
            bar, Side.SELL, Purpose.EXIT, position.amount, OrderStatus.SUBMITTED
        )
        self.broker.submit_exit(order.symbol, order.order_id)
        self.recorder.record_order(order)

    def try_entry(self, bar: Bar, position: Position) -> None:
        """Calculate the amount to buy and ask the risk rules."""
        account = self.broker.get_account()
        price = int_to_price(bar.close, self.feed.instrument.price_step)
        amount = self.risk_manager.size_entry(account, price)
        allowed, reason = self.risk_manager.check_buy(
            amount, price, account, position, self.day_start_equity
        )
        if allowed:
            self.send_entry(bar, amount)
        else:
            self.block_entry(bar, amount, reason)

    def send_entry(self, bar: Bar, amount: Decimal) -> None:
        """Order to buy the amount."""
        order = self.create_order(bar, Side.BUY, Purpose.ENTRY, amount, OrderStatus.SUBMITTED)
        self.broker.submit_entry(order.symbol, order.amount, order.order_id)
        self.recorder.record_order(order)

    def block_entry(self, bar: Bar, amount: Decimal, reason: str) -> None:
        """Record and log a buy that is not allowed."""
        order = self.create_order(bar, Side.BUY, Purpose.ENTRY, amount, OrderStatus.BLOCKED, reason)
        self.recorder.record_order(order)
        logger.info("Blocked the order %s: %s", order.order_id, reason)

    def create_order(
        self,
        bar: Bar,
        side: Side,
        purpose: Purpose,
        amount: Decimal,
        status: OrderStatus,
        reason: str = "",
    ) -> OrderRecord:
        """Describe an order for the signal of a bar."""
        return OrderRecord(
            order_id=self.create_order_id(bar, purpose),
            symbol=bar.symbol,
            time=bar.time,
            side=side,
            purpose=purpose,
            amount=amount,
            status=status,
            reason=reason,
        )

    def create_order_id(self, bar: Bar, purpose: Purpose) -> str:
        """Return an ID such as ma_crossover-BTC/USD-2025-11-01T00:03-entry-1."""
        time_text = bar.time.strftime("%Y-%m-%dT%H:%M")
        # The last part is the attempt number. Every order is only tried once for now.
        return f"{self.strategy_name}-{bar.symbol}-{time_text}-{purpose.value}-1"
