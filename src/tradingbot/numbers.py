"""Exact number handling for prices, money, and amounts."""

from decimal import ROUND_HALF_EVEN, Decimal

# Floats are not used for prices because they cannot store most decimal numbers exactly.
# For example, 0.1 + 0.2 gives 0.30000000000000004 with floats. Such small errors add up
# over many trades and can make two equal prices look different.


def check_finite(value: Decimal) -> None:
    """Raise ValueError if the value is nan or infinity."""
    if not value.is_finite():
        raise ValueError(f"The value must be a finite number, but it is {value}.")


def check_step(step: Decimal) -> None:
    """Raise ValueError if the step is not a finite number above zero."""
    # The finite check comes first because comparing nan with zero gives a different error.
    if not step.is_finite() or step <= 0:
        raise ValueError(f"The step must be a finite number above zero, but it is {step}.")


def to_decimal(value: int | float | str) -> Decimal:
    """Turn a number from outside into an exact Decimal."""
    # Decimal(0.1) would copy the float error, but str(0.1) gives the clean text "0.1".
    number = Decimal(str(value))
    check_finite(number)
    return number


def round_to_step(value: Decimal, step: Decimal) -> Decimal:
    """Round the value to the nearest multiple of the step, with halves to the even multiple."""
    check_finite(value)
    check_step(step)
    step_count = (value / step).to_integral_value(rounding=ROUND_HALF_EVEN)
    return step_count * step


def get_price_scale(price_step: Decimal) -> int:
    """Return 10 to the power of the number of decimal places in the step."""
    check_step(price_step)
    # normalize() removes zeros at the end, so 0.10 counts as one decimal place.
    exponent = price_step.normalize().as_tuple().exponent
    # A step such as 10 has a positive exponent, but it has no decimal places.
    decimal_places = max(0, -exponent)
    return 10**decimal_places


def price_to_int(price: Decimal, price_step: Decimal) -> int:
    """Round the price to the step and return it as a scaled whole number."""
    rounded_price = round_to_step(price, price_step)
    return int(rounded_price * get_price_scale(price_step))


def int_to_price(whole_number: int, price_step: Decimal) -> Decimal:
    """Turn a scaled whole number back into a Decimal price."""
    return Decimal(whole_number) / get_price_scale(price_step)
