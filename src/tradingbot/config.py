"""Load and check the settings file and the API keys."""

import os
import tomllib
from dataclasses import dataclass, fields
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

SUPPORTED_SOURCE = "alpaca"
SUPPORTED_STRATEGY = "ma_crossover"
# The price file always holds bars of this size. Longer bars are built from them.
SAVED_BAR_SIZE = "1Min"
# The sizes that the strategy can trade on.
BAR_LENGTHS = {
    "1Min": timedelta(minutes=1),
    "5Min": timedelta(minutes=5),
    "15Min": timedelta(minutes=15),
    "1Hour": timedelta(hours=1),
    "2Hour": timedelta(hours=2),
    "1Day": timedelta(days=1),
}
ALLOWED_BAR_SIZES = tuple(BAR_LENGTHS)


class ConfigError(Exception):
    """A problem in the settings file or the API keys."""


@dataclass(frozen=True)
class MarketSettings:
    """What to trade and where the prices come from."""

    symbol: str
    bar_size: str
    source: str


@dataclass(frozen=True)
class StrategySettings:
    """The strategy and its moving average lengths."""

    name: str
    short_window: int
    long_window: int


@dataclass(frozen=True)
class RiskSettings:
    """The limits that protect the account, in percent."""

    max_position_pct: Decimal
    stop_loss_pct: Decimal
    stop_limit_offset_pct: Decimal
    daily_loss_pct: Decimal


@dataclass(frozen=True)
class FeeSettings:
    """The trading fees, in percent."""

    alpaca: Decimal


@dataclass(frozen=True)
class BacktestSettings:
    """The starting money and the dates of a backtest."""

    initial_cash: Decimal
    start: date
    end: date


@dataclass(frozen=True)
class OptimizerSettings:
    """The values the optimizer tries, with ranges as (from, to, step)."""

    bar_sizes: tuple[str, ...]
    short_range: tuple[int, int, int]
    long_range: tuple[int, int, int]
    train_days: int
    test_days: int
    min_trades: int
    can_stay_out: bool


@dataclass(frozen=True)
class AlpacaSettings:
    """The limits for using the Alpaca service."""

    max_requests_per_minute: int


@dataclass(frozen=True)
class Settings:
    """All settings, with one field for each section of the file."""

    market: MarketSettings
    strategy: StrategySettings
    risk: RiskSettings
    fees: FeeSettings
    backtest: BacktestSettings
    optimizer: OptimizerSettings
    alpaca: AlpacaSettings


def load_settings(path: Path) -> Settings:
    """Read the settings file, check every value, and return the settings."""
    data = read_settings_file(path)
    check_section_names(data)
    return Settings(
        market=build_market(data["market"]),
        strategy=build_strategy(data["strategy"]),
        risk=build_risk(data["risk"]),
        fees=build_fees(data["fees"]),
        backtest=build_backtest(data["backtest"]),
        optimizer=build_optimizer(data["optimizer"]),
        alpaca=build_alpaca(data["alpaca"]),
    )


def load_api_keys(env_path: Path) -> tuple[str, str]:
    """Load the .env file and return the API key and the secret key."""
    try:
        load_dotenv(env_path)
    except UnicodeDecodeError:
        # "from None" hides the original error, because it holds the content of the file.
        raise ConfigError(f"{env_path} must be saved as UTF-8 text") from None
    api_key = read_api_key("ALPACA_API_KEY")
    secret_key = read_api_key("ALPACA_SECRET_KEY")
    return api_key, secret_key


def read_api_key(name: str) -> str:
    """Return one key from the environment variables."""
    key = os.environ.get(name, "").strip()
    if key == "":
        raise ConfigError(f"{name} is missing or empty. Add it to the .env file")
    return key


def read_settings_file(path: Path) -> dict:
    """Read the TOML file and return its content."""
    if not path.is_file():
        raise ConfigError(
            f"Settings file not found: {path}. Copy settings.example.toml to {path.name} first"
        )
    try:
        with path.open("rb") as file:
            return tomllib.load(file, parse_float=Decimal)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f"{path} is not a valid TOML file: {error}") from error


def build_market(values: dict) -> MarketSettings:
    """Check the market section and return its settings."""
    check_setting_names("market", values, MarketSettings)
    return MarketSettings(
        symbol=check_text("market.symbol", values["symbol"]),
        bar_size=check_bar_size("market.bar_size", values["bar_size"]),
        source=check_supported("market.source", values["source"], SUPPORTED_SOURCE),
    )


def build_strategy(values: dict) -> StrategySettings:
    """Check the strategy section and return its settings."""
    check_setting_names("strategy", values, StrategySettings)
    strategy = StrategySettings(
        name=check_supported("strategy.name", values["name"], SUPPORTED_STRATEGY),
        short_window=check_whole_number("strategy.short_window", values["short_window"]),
        long_window=check_whole_number("strategy.long_window", values["long_window"]),
    )
    check_window_order(strategy)
    return strategy


def build_risk(values: dict) -> RiskSettings:
    """Check the risk section and return its settings."""
    check_setting_names("risk", values, RiskSettings)
    return RiskSettings(
        max_position_pct=check_risk_percent("risk.max_position_pct", values["max_position_pct"]),
        stop_loss_pct=check_risk_percent("risk.stop_loss_pct", values["stop_loss_pct"]),
        stop_limit_offset_pct=check_risk_percent(
            "risk.stop_limit_offset_pct", values["stop_limit_offset_pct"]
        ),
        daily_loss_pct=check_risk_percent("risk.daily_loss_pct", values["daily_loss_pct"]),
    )


def build_fees(values: dict) -> FeeSettings:
    """Check the fees section and return its settings."""
    check_setting_names("fees", values, FeeSettings)
    return FeeSettings(alpaca=check_fee("fees.alpaca", values["alpaca"]))


def build_backtest(values: dict) -> BacktestSettings:
    """Check the backtest section and return its settings."""
    check_setting_names("backtest", values, BacktestSettings)
    backtest = BacktestSettings(
        initial_cash=check_cash("backtest.initial_cash", values["initial_cash"]),
        start=to_date("backtest.start", values["start"]),
        end=to_date("backtest.end", values["end"]),
    )
    check_date_order(backtest)
    return backtest


def build_optimizer(values: dict) -> OptimizerSettings:
    """Check the optimizer section and return its settings."""
    check_setting_names("optimizer", values, OptimizerSettings)
    return OptimizerSettings(
        bar_sizes=check_bar_sizes("optimizer.bar_sizes", values["bar_sizes"]),
        short_range=check_range("optimizer.short_range", values["short_range"]),
        long_range=check_range("optimizer.long_range", values["long_range"]),
        train_days=check_whole_number("optimizer.train_days", values["train_days"]),
        test_days=check_whole_number("optimizer.test_days", values["test_days"]),
        min_trades=check_whole_number("optimizer.min_trades", values["min_trades"]),
        can_stay_out=check_true_or_false("optimizer.can_stay_out", values["can_stay_out"]),
    )


def build_alpaca(values: dict) -> AlpacaSettings:
    """Check the alpaca section and return its settings."""
    check_setting_names("alpaca", values, AlpacaSettings)
    return AlpacaSettings(
        max_requests_per_minute=check_whole_number(
            "alpaca.max_requests_per_minute", values["max_requests_per_minute"]
        ),
    )


def get_field_names(settings_class: type) -> list[str]:
    """Return the field names of a settings dataclass."""
    return [field.name for field in fields(settings_class)]


def check_section_names(data: dict) -> None:
    """Check that the file has exactly the expected sections."""
    expected_names = get_field_names(Settings)
    # Unknown names come first, because a typing mistake also makes the right name missing.
    for name in data:
        if name not in expected_names:
            raise ConfigError(f"[{name}] is not a known section")
    for name in expected_names:
        if name not in data:
            raise ConfigError(f"Section [{name}] is missing")
        if not isinstance(data[name], dict):
            raise ConfigError(f"{name} must be a section, written as [{name}]")


def check_setting_names(section: str, values: dict, settings_class: type) -> None:
    """Check that a section has exactly the expected settings."""
    expected_names = get_field_names(settings_class)
    for name in values:
        if name not in expected_names:
            raise ConfigError(f"{section}.{name} is not a known setting")
    for name in expected_names:
        if name not in values:
            raise ConfigError(f"{section}.{name} is missing")


def check_text(name: str, value: object) -> str:
    """Check that a value is text and not empty."""
    if not isinstance(value, str) or value.strip() == "":
        raise ConfigError(f"{name} must be text in quotes and must not be empty")
    return value


def check_bar_size(name: str, value: object) -> str:
    """Check that a value is one of the allowed bar sizes."""
    if value not in ALLOWED_BAR_SIZES:
        raise ConfigError(f"{name} must be one of these values: {', '.join(ALLOWED_BAR_SIZES)}")
    return value


def check_bar_sizes(name: str, value: object) -> tuple[str, ...]:
    """Check that a list has only allowed bar sizes, and each one only once."""
    if not isinstance(value, list) or len(value) == 0:
        raise ConfigError(f'{name} must be a list with at least one bar size, such as ["1Min"]')
    bar_sizes = []
    for bar_size in value:
        if bar_size not in ALLOWED_BAR_SIZES:
            allowed_sizes = ", ".join(ALLOWED_BAR_SIZES)
            raise ConfigError(f"{name} must have only these values: {allowed_sizes}")
        if bar_size in bar_sizes:
            raise ConfigError(f'{name} must not have "{bar_size}" twice')
        bar_sizes.append(bar_size)
    return tuple(bar_sizes)


def check_true_or_false(name: str, value: object) -> bool:
    """Check that a value is true or false."""
    if not isinstance(value, bool):
        raise ConfigError(f"{name} must be true or false, without quotes")
    return value


def check_supported(name: str, value: object, supported_value: str) -> str:
    """Check that a value is the only one supported so far."""
    if value != supported_value:
        raise ConfigError(f'{name} must be "{supported_value}", the only one supported so far')
    return supported_value


def is_whole_number(value: object) -> bool:
    """Tell whether a value is a whole number of at least 1."""
    # Python counts true and false as numbers, so the exact type is compared.
    return type(value) is int and value >= 1


def check_whole_number(name: str, value: object) -> int:
    """Check that a value is a whole number of at least 1."""
    if not is_whole_number(value):
        raise ConfigError(f"{name} must be a whole number of at least 1, without quotes")
    return value


def check_window_order(strategy: StrategySettings) -> None:
    """Check that the short window is smaller than the long window."""
    if strategy.short_window >= strategy.long_window:
        raise ConfigError("strategy.short_window must be smaller than strategy.long_window")


def to_decimal(name: str, value: object) -> Decimal:
    """Turn a number from the file into a Decimal."""
    if type(value) is int:
        return Decimal(value)
    # TOML also allows the special values nan and inf, which are not usable numbers.
    if isinstance(value, Decimal) and value.is_finite():
        return value
    raise ConfigError(f"{name} must be a number, without quotes")


def check_risk_percent(name: str, value: object) -> Decimal:
    """Check that a risk percentage is above 0 and at most 100."""
    percent = to_decimal(name, value)
    if percent <= 0 or percent > 100:
        raise ConfigError(f"{name} must be above 0 and at most 100")
    return percent


def check_fee(name: str, value: object) -> Decimal:
    """Check that a fee is at least 0 and below 100 percent."""
    fee = to_decimal(name, value)
    if fee < 0 or fee >= 100:
        raise ConfigError(f"{name} must be at least 0 and below 100")
    return fee


def check_cash(name: str, value: object) -> Decimal:
    """Check that an amount of money is above 0."""
    cash = to_decimal(name, value)
    if cash <= 0:
        raise ConfigError(f"{name} must be above 0")
    return cash


def to_date(name: str, value: object) -> date:
    """Turn text such as "2025-11-01" into a date."""
    message = f'{name} must be a real date in quotes, such as "2025-11-01"'
    if not isinstance(value, str):
        raise ConfigError(message)
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ConfigError(message) from error


def check_date_order(backtest: BacktestSettings) -> None:
    """Check that the backtest starts before it ends."""
    if backtest.start >= backtest.end:
        raise ConfigError("backtest.start must be before backtest.end")


def check_range(name: str, value: object) -> tuple[int, int, int]:
    """Check that an optimizer range has a valid from, to, and step."""
    message = f"{name} must have three whole numbers of at least 1: [from, to, step]"
    if not isinstance(value, list) or len(value) != 3:
        raise ConfigError(message)
    for number in value:
        if not is_whole_number(number):
            raise ConfigError(message)
    range_from, range_to, step = value
    if range_from > range_to:
        raise ConfigError(f'{name} must not have a "from" that is larger than "to"')
    return range_from, range_to, step
