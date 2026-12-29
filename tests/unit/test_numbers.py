"""Tests for the exact number handling."""

from decimal import Decimal

import pytest

from tradingbot.numbers import (
    get_price_scale,
    int_to_price,
    price_to_int,
    round_to_step,
    to_decimal,
)


def test_price_becomes_whole_number_and_back() -> None:
    """Check that a price survives the way to a whole number and back."""
    price = Decimal("48231.971")
    price_step = Decimal("0.001")
    whole_number = price_to_int(price, price_step)
    assert whole_number == 48231971
    assert isinstance(whole_number, int)
    assert int_to_price(whole_number, price_step) == price


def test_to_decimal_adds_exactly() -> None:
    """Check that 0.1 and 0.2 from floats add up to exactly 0.3."""
    assert to_decimal(0.1) + to_decimal(0.2) == Decimal("0.3")


@pytest.mark.parametrize(
    ("value", "step", "expected"),
    [
        ("0.0005", "0.001", "0"),
        ("0.0015", "0.001", "0.002"),
        ("10.13", "0.05", "10.15"),
    ],
)
def test_round_to_step(value: str, step: str, expected: str) -> None:
    """Check rounding to the nearest step, with halves to the even multiple."""
    assert round_to_step(Decimal(value), Decimal(step)) == Decimal(expected)


@pytest.mark.parametrize(
    ("price_step", "expected_scale"),
    [
        (Decimal("0.001"), 1000),
        (Decimal("0.10"), 10),
        (Decimal("0.05"), 100),
        (Decimal("1"), 1),
        (Decimal("0.000000001"), 1000000000),
        (to_decimal(1e-09), 1000000000),
    ],
)
def test_get_price_scale(price_step: Decimal, expected_scale: int) -> None:
    """Check the price scale for different steps."""
    assert get_price_scale(price_step) == expected_scale


@pytest.mark.parametrize("wrong_step", ["0", "-0.001", "nan", "inf"])
def test_wrong_step_raises_error(wrong_step: str) -> None:
    """Check that every function with a step refuses a wrong step."""
    step = Decimal(wrong_step)
    with pytest.raises(ValueError, match="step must be"):
        round_to_step(Decimal("1"), step)
    with pytest.raises(ValueError, match="step must be"):
        get_price_scale(step)
    with pytest.raises(ValueError, match="step must be"):
        price_to_int(Decimal("1"), step)
    with pytest.raises(ValueError, match="step must be"):
        int_to_price(1, step)


@pytest.mark.parametrize("wrong_value", ["nan", "inf", "-inf"])
def test_value_that_is_not_finite_raises_error(wrong_value: str) -> None:
    """Check that nan and infinity are refused as values."""
    with pytest.raises(ValueError, match="finite number"):
        to_decimal(float(wrong_value))
    with pytest.raises(ValueError, match="finite number"):
        round_to_step(Decimal(wrong_value), Decimal("0.001"))
    with pytest.raises(ValueError, match="finite number"):
        price_to_int(Decimal(wrong_value), Decimal("0.001"))
