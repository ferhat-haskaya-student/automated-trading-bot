"""Tests for the risk rules."""

from decimal import Decimal

import pytest

from tradingbot.config import RiskSettings
from tradingbot.models import Account, Instrument, Position, PositionState
from tradingbot.risk import RiskManager

SYMBOL = "BTC/USD"
PRICE = Decimal(100)
DAY_START_EQUITY = Decimal(10000)


def make_risk_manager() -> RiskManager:
    """Create the rules with 10% per buy and 5% daily loss."""
    instrument = Instrument(SYMBOL, "alpaca", Decimal("0.001"), Decimal("0.000000001"))
    risk = RiskSettings(
        max_position_pct=Decimal(10),
        stop_loss_pct=Decimal(3),
        stop_limit_offset_pct=Decimal("0.5"),
        daily_loss_pct=Decimal(5),
    )
    return RiskManager(instrument, risk)


def make_account(equity: str) -> Account:
    """Create an account that holds only cash."""
    return Account(cash=Decimal(equity), equity=Decimal(equity))


def make_position(state: PositionState) -> Position:
    """Create a position in the given state."""
    return Position(SYMBOL, state, Decimal(0), None, None)


def check_buy(
    amount: str, equity: str = "10000", state: PositionState = PositionState.FLAT
) -> tuple[bool, str]:
    """Check a buy at a price of 100 on a day that started with 10000."""
    return make_risk_manager().check_buy(
        Decimal(amount), PRICE, make_account(equity), make_position(state), DAY_START_EQUITY
    )


@pytest.mark.parametrize(("price", "amount"), [("100", "10"), ("48231.971", "0.020733135")])
def test_size_is_ten_percent_rounded_down(price: str, amount: str) -> None:
    """Check the amount for 10% of an equity of 10000."""
    size = make_risk_manager().size_entry(make_account("10000"), Decimal(price))
    assert size == Decimal(amount)


def test_size_uses_the_equity_and_not_the_cash() -> None:
    """Check that the value of held coins counts for the size."""
    account = Account(cash=Decimal(2000), equity=Decimal(10000))
    assert make_risk_manager().size_entry(account, PRICE) == Decimal(10)


def test_normal_buy_is_allowed() -> None:
    """Check that a buy inside all limits has no reason against it."""
    assert check_buy("5") == (True, "")


@pytest.mark.parametrize("amount", ["0", "-1"])
def test_amount_must_be_above_zero(amount: str) -> None:
    """Check that a buy without a real amount is blocked."""
    assert check_buy(amount) == (False, f"The amount must be above zero, but it is {amount}.")


@pytest.mark.parametrize(
    "state", [PositionState.ENTRY_PENDING, PositionState.OPEN, PositionState.EXIT_PENDING]
)
def test_every_state_except_flat_is_blocked(state: PositionState) -> None:
    """Check that the same coin cannot be bought twice."""
    allowed, reason = check_buy("5", state=state)
    assert not allowed
    assert f"must be flat, but it is {state.value}" in reason


def test_buy_of_exactly_the_position_limit_is_allowed() -> None:
    """Check that a buy may cost exactly 10% of the equity."""
    assert check_buy("10") == (True, "")


def test_one_amount_step_above_the_position_limit_is_blocked() -> None:
    """Check that the smallest step above 10% is too much."""
    allowed, reason = check_buy("10.000000001")
    assert not allowed
    assert "costs 1000.000000100, which is above the position limit of 1000 " in reason


def test_equity_exactly_at_the_daily_loss_limit_is_blocked() -> None:
    """Check that a loss of exactly 5% stops buying."""
    allowed, reason = check_buy("5", equity="9500")
    assert not allowed
    assert "equity 9500 is at or below the daily loss limit of 9500.00 " in reason


def test_equity_just_above_the_daily_loss_limit_is_allowed() -> None:
    """Check that a loss of a little less than 5% still allows buying."""
    assert check_buy("5", equity="9500.01") == (True, "")


def test_too_small_account_gives_zero_and_is_blocked() -> None:
    """Check that an account that cannot pay for one amount step cannot buy."""
    risk_manager = make_risk_manager()
    # 10% of this equity is less than the price of one amount step, which is 0.0000001.
    account = make_account("0.0000009")
    amount = risk_manager.size_entry(account, PRICE)
    assert amount == 0

    position = make_position(PositionState.FLAT)
    allowed, reason = risk_manager.check_buy(amount, PRICE, account, position, account.equity)
    assert not allowed
    assert "amount must be above zero" in reason
