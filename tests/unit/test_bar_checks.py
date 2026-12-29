"""Tests for checking and converting raw bars."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from tradingbot.feeds.bar_checks import convert_bar, find_problem
from tradingbot.models import Bar, Instrument

BAR_TIME = datetime(2025, 11, 1, 0, 1, tzinfo=UTC)


def make_raw_bar(**changes: object) -> dict:
    """Create a good raw bar and apply the given changes."""
    raw_bar = {
        "t": "2025-11-01T00:01:00Z",
        "o": 100.5,
        "h": 102,
        "l": 99.25,
        "c": 101.125,
        "v": 0.5,
    }
    raw_bar.update(changes)
    return raw_bar


def test_good_bar_has_no_problem() -> None:
    """Check that a good bar is accepted as the first and as a later bar."""
    assert find_problem(make_raw_bar(), None) is None
    assert find_problem(make_raw_bar(), datetime(2025, 11, 1, tzinfo=UTC)) is None


def test_volume_of_zero_is_allowed() -> None:
    """Check that a bar without trades is accepted."""
    assert find_problem(make_raw_bar(v=0), None) is None


@pytest.mark.parametrize("name", ["t", "o", "h", "l", "c", "v"])
def test_missing_value_is_found(name: str) -> None:
    """Check that every value of a bar must be there."""
    raw_bar = make_raw_bar()
    del raw_bar[name]
    assert "is missing or not" in find_problem(raw_bar, None)


@pytest.mark.parametrize("name", ["o", "h", "l", "c", "v"])
@pytest.mark.parametrize("bad_value", [None, "abc", True, float("nan"), float("inf")])
def test_value_that_is_not_a_number_is_found(name: str, bad_value: object) -> None:
    """Check that prices and the volume must be real numbers."""
    problem = find_problem(make_raw_bar(**{name: bad_value}), None)
    assert "is missing or not a number" in problem


@pytest.mark.parametrize("bad_time", [None, 5, "soon", "2025-11-01T00:01:00"])
def test_wrong_time_is_found(bad_time: object) -> None:
    """Check that the time must be a real time with a time zone."""
    assert find_problem(make_raw_bar(t=bad_time), None) == "the time is missing or not valid"


@pytest.mark.parametrize("name", ["o", "h", "l", "c"])
@pytest.mark.parametrize("bad_price", [0, -1.5])
def test_price_of_zero_or_below_is_found(name: str, bad_price: float) -> None:
    """Check that every price must be above zero."""
    assert "price is zero or below" in find_problem(make_raw_bar(**{name: bad_price}), None)


def test_negative_volume_is_found() -> None:
    """Check that the volume must not be negative."""
    assert find_problem(make_raw_bar(v=-0.1), None) == "the volume is negative"


def test_high_below_low_is_found() -> None:
    """Check that the high price must not be below the low price."""
    problem = find_problem(make_raw_bar(h=99, l=99.25), None)
    assert problem == "the high price is below the low price"


def test_same_time_is_found() -> None:
    """Check that two bars must not have the same time."""
    assert find_problem(make_raw_bar(), BAR_TIME) == "it has the same time as the last bar"


def test_earlier_time_is_found() -> None:
    """Check that a bar must not come before the last bar."""
    last_time = datetime(2025, 11, 1, 0, 2, tzinfo=UTC)
    assert find_problem(make_raw_bar(), last_time) == "its time is before the last bar"


def test_good_bar_is_converted_exactly() -> None:
    """Check that prices become whole numbers and the volume an exact Decimal."""
    instrument = Instrument("BTC/USD", "alpaca", Decimal("0.001"), Decimal("0.000000001"))
    expected_bar = Bar("BTC/USD", BAR_TIME, 100500, 102000, 99250, 101125, Decimal("0.1"))
    assert convert_bar(make_raw_bar(v=0.1), instrument) == expected_bar
