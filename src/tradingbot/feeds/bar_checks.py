"""Check raw price bars from Alpaca and turn the good ones into Bar objects."""

from datetime import UTC, datetime
from decimal import Decimal

from tradingbot.models import Bar, Instrument
from tradingbot.numbers import price_to_int, to_decimal

# Alpaca uses one letter for each value of a bar.
PRICE_NAMES = {"o": "open price", "h": "high price", "l": "low price", "c": "close price"}


def find_problem(raw_bar: dict, last_time: datetime | None) -> str | None:
    """Return the reason why a raw bar is broken, or None if it is good."""
    # The missing values come first, because the other checks need all values.
    problem = find_missing_value(raw_bar)
    if problem is None:
        problem = find_wrong_number(raw_bar)
    if problem is None:
        problem = find_wrong_time(raw_bar, last_time)
    return problem


def find_missing_value(raw_bar: dict) -> str | None:
    """Return a reason if a value is missing or cannot be read."""
    if read_time(raw_bar) is None:
        return "the time is missing or not valid"
    for letter, name in PRICE_NAMES.items():
        if read_number(raw_bar, letter) is None:
            return f"the {name} is missing or not a number"
    if read_number(raw_bar, "v") is None:
        return "the volume is missing or not a number"
    return None


def find_wrong_number(raw_bar: dict) -> str | None:
    """Return a reason if a price or the volume is not possible."""
    for letter, name in PRICE_NAMES.items():
        if read_number(raw_bar, letter) <= 0:
            return f"the {name} is zero or below"
    # A volume of 0 is fine, because some minutes have no trades.
    if read_number(raw_bar, "v") < 0:
        return "the volume is negative"
    if read_number(raw_bar, "h") < read_number(raw_bar, "l"):
        return "the high price is below the low price"
    return None


def find_wrong_time(raw_bar: dict, last_time: datetime | None) -> str | None:
    """Return a reason if the bar does not come after the last bar."""
    if last_time is None:
        return None
    bar_time = read_time(raw_bar)
    if bar_time == last_time:
        return "it has the same time as the last bar"
    if bar_time < last_time:
        return "its time is before the last bar"
    return None


def read_number(raw_bar: dict, letter: str) -> Decimal | None:
    """Return one number of a raw bar, or None if it is missing or not a number."""
    value = raw_bar.get(letter)
    # Python counts true and false as numbers, so the exact type is compared.
    if type(value) not in (int, float):
        return None
    try:
        return to_decimal(value)
    except ValueError:
        # The value is nan or infinity.
        return None


def read_time(raw_bar: dict) -> datetime | None:
    """Return the time of a raw bar in UTC, or None if it is missing or not valid."""
    try:
        bar_time = datetime.fromisoformat(raw_bar.get("t"))
    except (TypeError, ValueError):
        return None
    # Without a time zone it is not clear which moment is meant.
    if bar_time.tzinfo is None:
        return None
    return bar_time.astimezone(UTC)


def convert_bar(raw_bar: dict, instrument: Instrument) -> Bar:
    """Turn a good raw bar into a Bar with exact numbers."""
    price_step = instrument.price_step
    return Bar(
        symbol=instrument.symbol,
        time=read_time(raw_bar),
        open=price_to_int(to_decimal(raw_bar["o"]), price_step),
        high=price_to_int(to_decimal(raw_bar["h"]), price_step),
        low=price_to_int(to_decimal(raw_bar["l"]), price_step),
        close=price_to_int(to_decimal(raw_bar["c"]), price_step),
        volume=to_decimal(raw_bar["v"]),
    )
