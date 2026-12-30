"""A simulated broker that holds the pretend account in a backtest."""

import logging
from dataclasses import dataclass, replace
from decimal import ROUND_CEILING, Decimal

from tradingbot.config import RiskSettings
from tradingbot.models import (
    Account,
    Bar,
    Fill,
    Instrument,
    Position,
    PositionState,
    Purpose,
    Side,
)
from tradingbot.numbers import get_price_scale, round_to_step

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WaitingOrder:
    """An order that the broker has to fill."""

    order_id: str
    purpose: Purpose
    amount: Decimal


def create_flat_position(symbol: str) -> Position:
    """Return a position without any coins."""
    return Position(symbol, PositionState.FLAT, Decimal(0), None, None)


class SimulatedBroker:
    """Fill orders for one instrument with the prices of past bars."""

    def __init__(
        self,
        instrument: Instrument,
        initial_cash: Decimal,
        fee_pct: Decimal,
        risk: RiskSettings,
    ) -> None:
        """Start with cash and without any coins."""
        self.instrument = instrument
        self.cash = initial_cash
        self.fee_rate = fee_pct / 100
        self.risk = risk
        # The scale is calculated only once, because on_bar runs for every bar.
        self.price_scale = get_price_scale(instrument.price_step)
        # In a symbol such as BTC/USD, the coin comes first and the currency second.
        self.coin, self.currency = instrument.symbol.split("/")
        self.positions = {instrument.symbol: create_flat_position(instrument.symbol)}
        self.waiting_order: WaitingOrder | None = None
        self.entry_order_id = ""
        self.last_close: int | None = None

    def on_bar(self, bar: Bar) -> list[Fill]:
        """Fill the waiting order, check the stop-loss, and return the trades."""
        self.check_symbol(bar.symbol)
        fills = self.fill_waiting_order(bar)
        fills += self.check_stop_loss(bar)
        self.last_close = bar.close
        return fills

    def get_account(self) -> Account:
        """Return the cash and the equity."""
        equity = self.cash
        if self.last_close is not None:
            position = self.get_position(self.instrument.symbol)
            equity += position.amount * self.to_price(self.last_close)
        return Account(self.cash, equity)

    def get_position(self, symbol: str) -> Position:
        """Return the position of a symbol."""
        self.check_symbol(symbol)
        return self.positions[symbol]

    def submit_entry(self, symbol: str, amount: Decimal, order_id: str) -> None:
        """Remember a buy order for the next bar."""
        position = self.get_position(symbol)
        if position.state is not PositionState.FLAT:
            raise ValueError(f"An entry needs a flat position, but it is {position.state.value}.")
        if amount <= 0:
            raise ValueError(f"The amount must be above zero, but it is {amount}.")
        self.waiting_order = WaitingOrder(order_id, Purpose.ENTRY, amount)
        self.positions[symbol] = replace(position, state=PositionState.ENTRY_PENDING)

    def submit_exit(self, symbol: str, order_id: str) -> None:
        """Remember a sell order for the next bar."""
        position = self.get_position(symbol)
        if position.state is not PositionState.OPEN:
            raise ValueError(f"An exit needs an open position, but it is {position.state.value}.")
        self.wait_for_sale(WaitingOrder(order_id, Purpose.EXIT, position.amount))

    def check_symbol(self, symbol: str) -> None:
        """Raise ValueError if the broker does not trade the symbol."""
        if symbol not in self.positions:
            raise ValueError(f"The broker does not trade {symbol}.")

    def wait_for_sale(self, order: WaitingOrder) -> None:
        """Keep a sell order until the next bar."""
        symbol = self.instrument.symbol
        self.waiting_order = order
        self.positions[symbol] = replace(self.positions[symbol], state=PositionState.EXIT_PENDING)

    def fill_waiting_order(self, bar: Bar) -> list[Fill]:
        """Fill the order from an earlier bar, if there is one."""
        order = self.waiting_order
        if order is None:
            return []
        self.waiting_order = None
        if order.purpose is Purpose.ENTRY:
            return self.buy(order, bar)

        price = bar.open
        if order.purpose is Purpose.STOP:
            limit_price = self.calculate_limit_price(self.positions[bar.symbol].stop_price)
            price = min(limit_price, bar.open)
        return [self.sell(order, price, bar)]

    def check_stop_loss(self, bar: Bar) -> list[Fill]:
        """Sell the open position if the price fell to the stop price."""
        position = self.positions[bar.symbol]
        if position.state is not PositionState.OPEN or bar.low > position.stop_price:
            return []

        stop_order_id = self.entry_order_id.replace("-entry-", "-stop-")
        order = WaitingOrder(stop_order_id, Purpose.STOP, position.amount)
        limit_price = self.calculate_limit_price(position.stop_price)
        if bar.low < limit_price:
            # The price fell below the limit, and a limit order never sells below its limit.
            # The bar does not show if there was enough time to sell before that, so the sale
            # is only finished on the next bar. It takes the lower of the limit price and the
            # open, because a backtest should rather show a result that is too bad than too good.
            self.wait_for_sale(order)
            return []
        return [self.sell(order, limit_price, bar)]

    def buy(self, order: WaitingOrder, bar: Bar) -> list[Fill]:
        """Buy at the open price, or reject the order if there is not enough cash."""
        cost = order.amount * self.to_price(bar.open)
        if cost > self.cash:
            logger.warning(
                "Rejected the buy %s: it costs %s, but the cash is %s",
                order.order_id,
                cost,
                self.cash,
            )
            self.positions[bar.symbol] = create_flat_position(bar.symbol)
            return []

        fee = self.calculate_coin_fee(order.amount)
        self.cash -= cost
        self.entry_order_id = order.order_id
        self.positions[bar.symbol] = Position(
            symbol=bar.symbol,
            state=PositionState.OPEN,
            amount=order.amount - fee,
            entry_price=bar.open,
            stop_price=self.calculate_stop_price(bar.open),
        )
        return [self.create_fill(order, bar, Side.BUY, bar.open, fee, self.coin)]

    def sell(self, order: WaitingOrder, price: int, bar: Bar) -> Fill:
        """Sell the whole position at the given price."""
        income = order.amount * self.to_price(price)
        fee = income * self.fee_rate
        self.cash += income - fee
        self.positions[bar.symbol] = create_flat_position(bar.symbol)
        return self.create_fill(order, bar, Side.SELL, price, fee, self.currency)

    def create_fill(
        self, order: WaitingOrder, bar: Bar, side: Side, price: int, fee: Decimal, fee_asset: str
    ) -> Fill:
        """Describe a finished trade."""
        return Fill(
            order_id=order.order_id,
            symbol=bar.symbol,
            time=bar.time,
            side=side,
            purpose=order.purpose,
            price=price,
            amount=order.amount,
            fee=fee,
            fee_asset=fee_asset,
        )

    def calculate_coin_fee(self, amount: Decimal) -> Decimal:
        """Return the fee of a buy in the coin, rounded up to the amount step."""
        amount_step = self.instrument.amount_step
        step_count = (amount * self.fee_rate / amount_step).to_integral_value(ROUND_CEILING)
        return step_count * amount_step

    def calculate_stop_price(self, entry_price: int) -> int:
        """Return the price at which the stop-loss starts to sell."""
        return self.lower_price(entry_price, self.risk.stop_loss_pct)

    def calculate_limit_price(self, stop_price: int) -> int:
        """Return the lowest price that the stop-loss order accepts."""
        return self.lower_price(stop_price, self.risk.stop_limit_offset_pct)

    def lower_price(self, price: int, percent: Decimal) -> int:
        """Return the price minus some percent, rounded to the price step."""
        exact_price = self.to_price(price) * (1 - percent / 100)
        rounded_price = round_to_step(exact_price, self.instrument.price_step)
        return int(rounded_price * self.price_scale)

    def to_price(self, whole_number: int) -> Decimal:
        """Turn a whole-number price into a Decimal price."""
        return Decimal(whole_number) / self.price_scale
