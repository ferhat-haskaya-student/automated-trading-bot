"""Risk rules that are checked before every buy."""

from decimal import Decimal

from tradingbot.config import RiskSettings
from tradingbot.models import Account, Instrument, Position, PositionState


class RiskManager:
    """Decide how much to buy and whether a buy is allowed."""

    # The rules are only for buying. A sale is never blocked, because it lowers the risk.
    # The stop-loss is not here, because the broker handles it.

    def __init__(self, instrument: Instrument, risk: RiskSettings) -> None:
        """Remember the instrument and the limits."""
        self.instrument = instrument
        self.risk = risk

    def size_entry(self, account: Account, price: Decimal) -> Decimal:
        """Return the largest amount that keeps the buy inside the position limit."""
        amount_step = self.instrument.amount_step
        price_of_one_step = price * amount_step
        # The // operator drops the part after the decimal point, so the amount is rounded down.
        step_count = self.calculate_max_cost(account) // price_of_one_step
        return step_count * amount_step

    def check_buy(
        self,
        amount: Decimal,
        price: Decimal,
        account: Account,
        position: Position,
        day_start_equity: Decimal,
    ) -> tuple[bool, str]:
        """Return whether the buy is allowed, and the reason if it is not."""
        reason = self.check_amount(amount)
        if reason == "":
            reason = self.check_position(position)
        if reason == "":
            reason = self.check_cost(amount, price, account)
        if reason == "":
            reason = self.check_daily_loss(account, day_start_equity)
        return reason == "", reason

    def check_amount(self, amount: Decimal) -> str:
        """Return a reason if the amount is not above zero."""
        # The amount of a very small account can be rounded down to zero.
        if amount <= 0:
            return f"The amount must be above zero, but it is {amount:f}."
        return ""

    def check_position(self, position: Position) -> str:
        """Return a reason if the position is not flat."""
        # Without this rule, the same coin could be bought twice.
        if position.state is not PositionState.FLAT:
            return (
                f"The position of {position.symbol} must be flat, but it is "
                f"{position.state.value} with an amount of {position.amount:f}."
            )
        return ""

    def check_cost(self, amount: Decimal, price: Decimal, account: Account) -> str:
        """Return a reason if the buy costs more than the position limit."""
        cost = amount * price
        max_cost = self.calculate_max_cost(account)
        if cost > max_cost:
            return (
                f"The buy costs {cost:f}, which is above the position limit of {max_cost:f} "
                f"({self.risk.max_position_pct:f}% of the equity {account.equity:f})."
            )
        return ""

    def check_daily_loss(self, account: Account, day_start_equity: Decimal) -> str:
        """Return a reason if the account lost too much since the start of the day."""
        # Open positions count too, because the equity includes their value.
        lowest_equity = day_start_equity * (1 - self.risk.daily_loss_pct / 100)
        if account.equity <= lowest_equity:
            return (
                f"The equity {account.equity:f} is at or below the daily loss limit of "
                f"{lowest_equity:f} ({self.risk.daily_loss_pct:f}% below the day start of "
                f"{day_start_equity:f})."
            )
        return ""

    def calculate_max_cost(self, account: Account) -> Decimal:
        """Return the most money that one buy may cost."""
        return account.equity * self.risk.max_position_pct / 100
