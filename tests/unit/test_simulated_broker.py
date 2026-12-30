"""Tests for the simulated broker."""

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from tradingbot.brokers.simulated import SimulatedBroker
from tradingbot.config import RiskSettings
from tradingbot.models import Account, Bar, Fill, Instrument, PositionState, Purpose, Side

SYMBOL = "BTC/USD"
ENTRY_ID = "BTCUSD-entry-1"
STOP_ID = "BTCUSD-stop-1"
EXIT_ID = "BTCUSD-exit-1"


def get_time(minute: int) -> datetime:
    """Return the start time of a bar."""
    return datetime(2025, 11, 1, tzinfo=UTC) + timedelta(minutes=minute)


def make_bar(minute: int, open_price: int, low: int | None = None) -> Bar:
    """Create a bar that closes at its open price. The price scale is 1000."""
    if low is None:
        low = open_price
    return Bar(SYMBOL, get_time(minute), open_price, open_price, low, open_price, Decimal(1))


def make_broker() -> SimulatedBroker:
    """Create a broker with 10000 cash and without any coins."""
    instrument = Instrument(SYMBOL, "alpaca", Decimal("0.001"), Decimal("0.000000001"))
    risk = RiskSettings(
        max_position_pct=Decimal(10),
        stop_loss_pct=Decimal(3),
        stop_limit_offset_pct=Decimal("0.5"),
        daily_loss_pct=Decimal(5),
    )
    return SimulatedBroker(instrument, Decimal(10000), Decimal("0.25"), risk)


def make_broker_with_coins() -> SimulatedBroker:
    """Create a broker that bought 10 coins at an open of 100 on bar 1."""
    broker = make_broker()
    broker.submit_entry(SYMBOL, Decimal(10), ENTRY_ID)
    broker.on_bar(make_bar(1, 100_000))
    return broker


def check_is_flat(broker: SimulatedBroker) -> None:
    """Check that the broker holds no coins and no old prices."""
    position = broker.get_position(SYMBOL)
    assert position.state is PositionState.FLAT
    assert position.amount == 0
    assert position.entry_price is None
    assert position.stop_price is None


def test_buy_changes_cash_and_position() -> None:
    """Check the cash, the position, and both stop-loss prices after a buy."""
    broker = make_broker_with_coins()
    position = broker.get_position(SYMBOL)
    assert broker.get_account().cash == Decimal(9000)
    assert position.state is PositionState.OPEN
    assert position.amount == Decimal("9.975")
    assert position.entry_price == 100_000
    assert position.stop_price == 97_000
    assert broker.calculate_limit_price(position.stop_price) == 96_515


def test_buy_fill_has_the_right_values() -> None:
    """Check every value of a buy, with the fee in the coin."""
    broker = make_broker()
    broker.submit_entry(SYMBOL, Decimal(10), ENTRY_ID)
    expected_fill = Fill(
        order_id=ENTRY_ID,
        symbol=SYMBOL,
        time=get_time(1),
        side=Side.BUY,
        purpose=Purpose.ENTRY,
        price=100_000,
        amount=Decimal(10),
        fee=Decimal("0.025"),
        fee_asset="BTC",
    )
    assert broker.on_bar(make_bar(1, 100_000)) == [expected_fill]


def test_normal_exit_sells_at_the_open() -> None:
    """Check every value of a normal sale, with the fee in the currency."""
    broker = make_broker_with_coins()
    broker.submit_exit(SYMBOL, EXIT_ID)
    expected_fill = Fill(
        order_id=EXIT_ID,
        symbol=SYMBOL,
        time=get_time(2),
        side=Side.SELL,
        purpose=Purpose.EXIT,
        price=110_000,
        amount=Decimal("9.975"),
        fee=Decimal("2.743125"),
        fee_asset="USD",
    )
    assert broker.on_bar(make_bar(2, 110_000)) == [expected_fill]
    assert broker.get_account().cash == Decimal("10094.506875")
    check_is_flat(broker)


def test_stop_sells_at_the_limit_price_on_the_same_bar() -> None:
    """Check a low between the limit price and the stop price."""
    broker = make_broker_with_coins()
    expected_fill = Fill(
        order_id=STOP_ID,
        symbol=SYMBOL,
        time=get_time(2),
        side=Side.SELL,
        purpose=Purpose.STOP,
        price=96_515,
        amount=Decimal("9.975"),
        fee=Decimal("2.4068428125"),
        fee_asset="USD",
    )
    assert broker.on_bar(make_bar(2, 99_000, low=96_800)) == [expected_fill]
    assert broker.get_account().cash == Decimal("9960.3302821875")
    check_is_flat(broker)


@pytest.mark.parametrize(
    ("next_open", "sale_price", "cash"),
    [(94_000, 94_000, "9935.305875"), (99_000, 96_515, "9960.3302821875")],
)
def test_low_below_the_limit_sells_on_the_next_bar(
    next_open: int, sale_price: int, cash: str
) -> None:
    """Check that the sale waits for one bar and takes the lower price."""
    broker = make_broker_with_coins()
    assert broker.on_bar(make_bar(2, 99_000, low=95_000)) == []
    assert broker.get_position(SYMBOL).state is PositionState.EXIT_PENDING
    assert broker.get_position(SYMBOL).amount == Decimal("9.975")

    fills = broker.on_bar(make_bar(3, next_open))
    assert len(fills) == 1
    assert fills[0].order_id == STOP_ID
    assert fills[0].side is Side.SELL
    assert fills[0].purpose is Purpose.STOP
    assert fills[0].time == get_time(3)
    assert fills[0].price == sale_price
    assert broker.get_account().cash == Decimal(cash)
    check_is_flat(broker)


@pytest.mark.parametrize("low", [97_000, 96_515])
def test_low_exactly_at_the_stop_or_limit_price_sells(low: int) -> None:
    """Check that both exact prices still sell on the same bar."""
    fills = make_broker_with_coins().on_bar(make_bar(2, 99_000, low=low))
    assert len(fills) == 1
    assert fills[0].price == 96_515


def test_low_just_above_the_stop_price_does_not_sell() -> None:
    """Check that a low of 97.001 keeps the position open."""
    broker = make_broker_with_coins()
    assert broker.on_bar(make_bar(2, 99_000, low=97_001)) == []
    assert broker.get_position(SYMBOL).state is PositionState.OPEN


def test_stop_works_on_the_bar_of_the_buy() -> None:
    """Check that one bar can hold the buy and the stop sale."""
    broker = make_broker()
    broker.submit_entry(SYMBOL, Decimal(10), ENTRY_ID)
    fills = broker.on_bar(make_bar(1, 100_000, low=96_800))
    assert [fill.purpose for fill in fills] == [Purpose.ENTRY, Purpose.STOP]
    assert [fill.order_id for fill in fills] == [ENTRY_ID, STOP_ID]
    assert broker.get_account().cash == Decimal("9960.3302821875")
    check_is_flat(broker)


def test_orders_are_not_filled_on_the_bar_they_were_submitted() -> None:
    """Check that an order changes nothing until the next bar."""
    broker = make_broker()
    assert broker.on_bar(make_bar(1, 100_000)) == []
    broker.submit_entry(SYMBOL, Decimal(10), ENTRY_ID)
    assert broker.get_position(SYMBOL).state is PositionState.ENTRY_PENDING
    assert broker.get_position(SYMBOL).amount == 0
    assert broker.get_account().cash == Decimal(10000)

    # The price of the next bar is used, not the price that was known before.
    assert broker.on_bar(make_bar(2, 101_000))[0].price == 101_000
    broker.submit_exit(SYMBOL, EXIT_ID)
    assert broker.get_position(SYMBOL).state is PositionState.EXIT_PENDING
    assert broker.get_position(SYMBOL).amount == Decimal("9.975")
    assert broker.get_account().cash == Decimal(8990)


def test_real_test_order_gives_the_same_amount() -> None:
    """Check the amount that was received for a real test order of 0.001 coins."""
    broker = make_broker()
    broker.submit_entry(SYMBOL, Decimal("0.001"), ENTRY_ID)
    broker.on_bar(make_bar(1, 100_000))
    assert broker.get_position(SYMBOL).amount == Decimal("0.0009975")


def test_coin_fee_is_rounded_up_to_the_amount_step() -> None:
    """Check that a fee of 2.5 amount steps becomes 3 steps."""
    assert make_broker().calculate_coin_fee(Decimal("0.000001")) == Decimal("0.000000003")


def test_equity_before_while_holding_and_after() -> None:
    """Check that the equity follows the last close price while coins are held."""
    broker = make_broker()
    assert broker.get_account() == Account(Decimal(10000), Decimal(10000))

    broker.submit_entry(SYMBOL, Decimal(10), ENTRY_ID)
    broker.on_bar(make_bar(1, 100_000))
    assert broker.get_account() == Account(Decimal(9000), Decimal("9997.5"))
    broker.on_bar(make_bar(2, 105_000))
    assert broker.get_account() == Account(Decimal(9000), Decimal("10047.375"))

    broker.submit_exit(SYMBOL, EXIT_ID)
    broker.on_bar(make_bar(3, 110_000))
    assert broker.get_account() == Account(Decimal("10094.506875"), Decimal("10094.506875"))


def test_too_expensive_buy_is_rejected(caplog: pytest.LogCaptureFixture) -> None:
    """Check that a rejected buy is logged and does not block the next one."""
    broker = make_broker()
    broker.submit_entry(SYMBOL, Decimal("100.001"), ENTRY_ID)
    assert broker.on_bar(make_bar(1, 100_000)) == []
    assert broker.get_account().cash == Decimal(10000)
    check_is_flat(broker)
    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.WARNING
    assert ENTRY_ID in caplog.messages[0]

    # This buy costs exactly all the cash, which is still allowed.
    broker.submit_entry(SYMBOL, Decimal(100), "BTCUSD-entry-2")
    assert len(broker.on_bar(make_bar(2, 100_000))) == 1
    assert broker.get_account().cash == 0


@pytest.mark.parametrize("amount", [Decimal(0), Decimal(-1)])
def test_entry_needs_an_amount_above_zero(amount: Decimal) -> None:
    """Check that an entry without a real amount is refused."""
    with pytest.raises(ValueError, match="above zero"):
        make_broker().submit_entry(SYMBOL, amount, ENTRY_ID)


def test_entry_needs_a_flat_position() -> None:
    """Check that an entry is refused while another one waits or is open."""
    broker = make_broker()
    broker.submit_entry(SYMBOL, Decimal(10), ENTRY_ID)
    with pytest.raises(ValueError, match="flat position"):
        broker.submit_entry(SYMBOL, Decimal(10), "BTCUSD-entry-2")
    broker.on_bar(make_bar(1, 100_000))
    with pytest.raises(ValueError, match="flat position"):
        broker.submit_entry(SYMBOL, Decimal(10), "BTCUSD-entry-2")


def test_exit_needs_an_open_position() -> None:
    """Check that an exit is refused without coins and while a sale is waiting."""
    with pytest.raises(ValueError, match="open position"):
        make_broker().submit_exit(SYMBOL, EXIT_ID)
    broker = make_broker_with_coins()
    broker.submit_exit(SYMBOL, EXIT_ID)
    with pytest.raises(ValueError, match="open position"):
        broker.submit_exit(SYMBOL, "BTCUSD-exit-2")


def test_unknown_symbol_is_refused() -> None:
    """Check that the broker only accepts the symbol of its instrument."""
    with pytest.raises(ValueError, match="does not trade ETH/USD"):
        make_broker().submit_entry("ETH/USD", Decimal(1), ENTRY_ID)
