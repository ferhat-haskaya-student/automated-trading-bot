"""Tests for loading and checking the settings and the API keys."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from tradingbot.config import ConfigError, load_api_keys, load_settings

EXAMPLE_PATH = Path(__file__).parents[2] / "settings.example.toml"


def write_changed_settings(folder: Path, old_text: str, new_text: str) -> Path:
    """Copy the example settings with one change and return the new path."""
    text = EXAMPLE_PATH.read_text(encoding="utf-8")
    # Without this check, a wrong old_text would leave the copy unchanged.
    assert text.count(old_text) == 1
    settings_path = folder / "settings.toml"
    settings_path.write_text(text.replace(old_text, new_text), encoding="utf-8")
    return settings_path


def check_error(folder: Path, old_text: str, new_text: str, expected_text: str) -> None:
    """Check that one change gives a ConfigError with the expected text."""
    settings_path = write_changed_settings(folder, old_text, new_text)
    with pytest.raises(ConfigError) as error_info:
        load_settings(settings_path)
    assert expected_text in str(error_info.value)


@pytest.fixture
def empty_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove the API keys from the environment during one test."""
    for name in ["ALPACA_API_KEY", "ALPACA_SECRET_KEY"]:
        # Setting the key first makes pytest clean it up after the test.
        monkeypatch.setenv(name, "temporary")
        monkeypatch.delenv(name)


def test_example_market_and_strategy_load() -> None:
    """Check the market and strategy values of the example file."""
    settings = load_settings(EXAMPLE_PATH)
    assert settings.market.symbol == "BTC/USD"
    assert settings.market.bar_size == "1Min"
    assert settings.market.source == "alpaca"
    assert settings.strategy.name == "ma_crossover"
    assert settings.strategy.short_window == 10
    assert settings.strategy.long_window == 30


def test_example_backtest_optimizer_and_alpaca_load() -> None:
    """Check the backtest, optimizer, and alpaca values of the example file."""
    settings = load_settings(EXAMPLE_PATH)
    assert settings.backtest.start == date(2025, 11, 1)
    assert settings.backtest.end == date(2026, 11, 1)
    assert settings.optimizer.bar_sizes == ("1Min", "5Min", "15Min", "1Hour", "2Hour")
    assert settings.optimizer.can_stay_out is True
    assert settings.optimizer.short_range == (5, 30, 5)
    assert settings.optimizer.long_range == (20, 100, 20)
    assert settings.optimizer.train_days == 60
    assert settings.optimizer.test_days == 14
    assert settings.optimizer.min_trades == 10
    assert settings.alpaca.max_requests_per_minute == 200


def test_example_decimal_values_are_exact() -> None:
    """Check that percentages, the fee, and the cash are exact Decimal values."""
    settings = load_settings(EXAMPLE_PATH)
    expected_values = [
        (settings.risk.max_position_pct, Decimal("10")),
        (settings.risk.stop_loss_pct, Decimal("3")),
        (settings.risk.stop_limit_offset_pct, Decimal("0.5")),
        (settings.risk.daily_loss_pct, Decimal("5")),
        (settings.fees.alpaca, Decimal("0.25")),
        (settings.backtest.initial_cash, Decimal("10000")),
    ]
    for value, expected_value in expected_values:
        assert isinstance(value, Decimal)
        assert value == expected_value


def test_changed_coin_is_loaded(tmp_path: Path) -> None:
    """Check that a different coin in the file changes the loaded coin."""
    settings_path = write_changed_settings(tmp_path, '"BTC/USD"', '"ETH/USD"')
    assert load_settings(settings_path).market.symbol == "ETH/USD"


def test_changed_window_is_loaded(tmp_path: Path) -> None:
    """Check that a different window in the file changes the loaded window."""
    settings_path = write_changed_settings(tmp_path, "short_window = 10", "short_window = 12")
    assert load_settings(settings_path).strategy.short_window == 12


def test_missing_file_gives_error(tmp_path: Path) -> None:
    """Check that a missing settings file is reported."""
    with pytest.raises(ConfigError, match="not found"):
        load_settings(tmp_path / "settings.toml")


def test_invalid_toml_gives_error(tmp_path: Path) -> None:
    """Check that a file with broken TOML is reported."""
    check_error(tmp_path, "[market]", "[market", "not a valid TOML file")


def test_missing_section_gives_error(tmp_path: Path) -> None:
    """Check that a missing section is reported."""
    check_error(tmp_path, "[fees]", "", "[fees] is missing")


def test_unknown_section_gives_error(tmp_path: Path) -> None:
    """Check that a section with a typing mistake is reported."""
    check_error(tmp_path, "[fees]", "[feees]", "[feees] is not a known section")


def test_section_written_as_value_gives_error(tmp_path: Path) -> None:
    """Check that a section name used for a single value is reported."""
    settings_path = tmp_path / "settings.toml"
    settings_path.write_text("market = 5", encoding="utf-8")
    with pytest.raises(ConfigError, match="market must be a section"):
        load_settings(settings_path)


def test_missing_setting_gives_error(tmp_path: Path) -> None:
    """Check that a missing setting is reported."""
    check_error(tmp_path, "stop_loss_pct = 3", "", "risk.stop_loss_pct is missing")


def test_unknown_setting_gives_error(tmp_path: Path) -> None:
    """Check that a setting with a typing mistake is reported."""
    check_error(tmp_path, "symbol =", "symbl =", "market.symbl is not a known setting")


@pytest.mark.parametrize(
    ("old_text", "new_text", "setting"),
    [
        ('symbol = "BTC/USD"', 'symbol = ""', "market.symbol"),
        ('symbol = "BTC/USD"', "symbol = 5", "market.symbol"),
    ],
)
def test_empty_text_gives_error(tmp_path: Path, old_text: str, new_text: str, setting: str) -> None:
    """Check that the symbol must be text that is not empty."""
    check_error(tmp_path, old_text, new_text, setting)


@pytest.mark.parametrize("bar_size", ["1Min", "5Min", "15Min", "1Hour", "2Hour", "1Day"])
def test_allowed_bar_size_is_loaded(tmp_path: Path, bar_size: str) -> None:
    """Check that every allowed bar size can be used."""
    new_text = f'bar_size = "{bar_size}"'
    settings_path = write_changed_settings(tmp_path, 'bar_size = "1Min"', new_text)
    assert load_settings(settings_path).market.bar_size == bar_size


@pytest.mark.parametrize("bad_value", ['"2Min"', '"1min"', '" "', "5"])
def test_wrong_bar_size_lists_allowed_values(tmp_path: Path, bad_value: str) -> None:
    """Check that the error for a wrong bar size lists the allowed values."""
    allowed_sizes = "1Min, 5Min, 15Min, 1Hour, 2Hour, 1Day"
    expected_text = f"market.bar_size must be one of these values: {allowed_sizes}"
    check_error(tmp_path, 'bar_size = "1Min"', f"bar_size = {bad_value}", expected_text)


@pytest.mark.parametrize(
    ("old_text", "new_text", "setting"),
    [
        ('source = "alpaca"', 'source = "other"', "market.source"),
        ('name = "ma_crossover"', 'name = "other"', "strategy.name"),
    ],
)
def test_unsupported_choice_gives_error(
    tmp_path: Path, old_text: str, new_text: str, setting: str
) -> None:
    """Check that an unsupported source or strategy is reported."""
    check_error(tmp_path, old_text, new_text, setting)


@pytest.mark.parametrize("bad_value", ["0", "1.5", '"10"', "true"])
@pytest.mark.parametrize(
    ("old_text", "setting"),
    [
        ("short_window = 10", "strategy.short_window"),
        ("long_window = 30", "strategy.long_window"),
        ("train_days = 60", "optimizer.train_days"),
        ("test_days = 14", "optimizer.test_days"),
        ("min_trades = 10", "optimizer.min_trades"),
        ("max_requests_per_minute = 200", "alpaca.max_requests_per_minute"),
    ],
)
def test_bad_whole_number_gives_error(
    tmp_path: Path, old_text: str, setting: str, bad_value: str
) -> None:
    """Check that these settings must be whole numbers of at least 1."""
    setting_name = setting.split(".")[1]
    expected_text = f"{setting} must be a whole number"
    check_error(tmp_path, old_text, f"{setting_name} = {bad_value}", expected_text)


@pytest.mark.parametrize("short_window", [30, 31])
def test_short_window_not_smaller_gives_error(tmp_path: Path, short_window: int) -> None:
    """Check that the short window must be smaller than the long window."""
    new_text = f"short_window = {short_window}"
    check_error(tmp_path, "short_window = 10", new_text, "strategy.short_window must be smaller")


@pytest.mark.parametrize("bad_value", ["0", "-1", "100.1", '"3"', "true", "nan", "inf"])
@pytest.mark.parametrize(
    ("old_text", "setting"),
    [
        ("max_position_pct = 10", "risk.max_position_pct"),
        ("stop_loss_pct = 3", "risk.stop_loss_pct"),
        ("stop_limit_offset_pct = 0.5", "risk.stop_limit_offset_pct"),
        ("daily_loss_pct = 5", "risk.daily_loss_pct"),
    ],
)
def test_bad_risk_percent_gives_error(
    tmp_path: Path, old_text: str, setting: str, bad_value: str
) -> None:
    """Check that risk percentages must be above 0 and at most 100."""
    setting_name = setting.split(".")[1]
    check_error(tmp_path, old_text, f"{setting_name} = {bad_value}", f"{setting} must be")


def test_risk_percent_can_be_100(tmp_path: Path) -> None:
    """Check that exactly 100 percent is allowed for a risk setting."""
    settings_path = write_changed_settings(
        tmp_path, "max_position_pct = 10", "max_position_pct = 100"
    )
    assert load_settings(settings_path).risk.max_position_pct == Decimal("100")


@pytest.mark.parametrize("bad_value", ["-0.1", "100"])
def test_bad_fee_gives_error(tmp_path: Path, bad_value: str) -> None:
    """Check that the fee must be at least 0 and below 100."""
    check_error(tmp_path, "alpaca = 0.25", f"alpaca = {bad_value}", "fees.alpaca")


def test_fee_can_be_zero(tmp_path: Path) -> None:
    """Check that a fee of 0 is allowed."""
    settings_path = write_changed_settings(tmp_path, "alpaca = 0.25", "alpaca = 0")
    assert load_settings(settings_path).fees.alpaca == Decimal("0")


@pytest.mark.parametrize("bad_value", ["0", "-100"])
def test_bad_cash_gives_error(tmp_path: Path, bad_value: str) -> None:
    """Check that the initial cash must be above 0."""
    new_text = f"initial_cash = {bad_value}"
    check_error(tmp_path, "initial_cash = 10000", new_text, "backtest.initial_cash")


@pytest.mark.parametrize("bad_value", ['"2025-02-30"', '"soon"', "5"])
def test_bad_date_gives_error(tmp_path: Path, bad_value: str) -> None:
    """Check that a value that is not a real date is reported."""
    check_error(tmp_path, 'start = "2025-11-01"', f"start = {bad_value}", "backtest.start")


@pytest.mark.parametrize("start", ["2026-11-01", "2026-11-02"])
def test_start_not_before_end_gives_error(tmp_path: Path, start: str) -> None:
    """Check that the backtest must start before it ends."""
    new_text = f'start = "{start}"'
    check_error(tmp_path, 'start = "2025-11-01"', new_text, "backtest.start must be before")


@pytest.mark.parametrize("bad_value", ["5", "[5, 30]", "[0, 30, 5]", "[5, 30, 1.5]", "[31, 30, 5]"])
@pytest.mark.parametrize(
    ("old_text", "setting"),
    [
        ("short_range = [5, 30, 5]", "optimizer.short_range"),
        ("long_range = [20, 100, 20]", "optimizer.long_range"),
    ],
)
def test_bad_range_gives_error(tmp_path: Path, old_text: str, setting: str, bad_value: str) -> None:
    """Check that a range needs three whole numbers with from not above to."""
    setting_name = setting.split(".")[1]
    check_error(tmp_path, old_text, f"{setting_name} = {bad_value}", setting)


@pytest.mark.parametrize(
    ("bad_value", "expected_text"),
    [
        ('"1Min"', "must be a list"),
        ("[]", "must be a list with at least one"),
        ('["1Min", "2Min"]', "must have only these values: 1Min, 5Min, 15Min, 1Hour, 2Hour, 1Day"),
        ("[5]", "must have only these values"),
        ('["1Min", "5Min", "1Min"]', 'must not have "1Min" twice'),
    ],
)
def test_bad_bar_sizes_give_error(tmp_path: Path, bad_value: str, expected_text: str) -> None:
    """Check a value that is not a list, an empty list, a wrong size, and a repeated size."""
    old_text = 'bar_sizes = ["1Min", "5Min", "15Min", "1Hour", "2Hour"]'
    new_text = f"bar_sizes = {bad_value}"
    check_error(tmp_path, old_text, new_text, f"optimizer.bar_sizes {expected_text}")


@pytest.mark.parametrize("bad_value", ['"true"', "1", "0"])
def test_bad_can_stay_out_gives_error(tmp_path: Path, bad_value: str) -> None:
    """Check that only true and false are allowed, and no numbers or text."""
    new_text = f"can_stay_out = {bad_value}"
    expected_text = "optimizer.can_stay_out must be true or false"
    check_error(tmp_path, "can_stay_out = true", new_text, expected_text)


@pytest.mark.usefixtures("empty_environment")
def test_api_keys_are_read(tmp_path: Path) -> None:
    """Check that both keys are read from the given file."""
    env_path = tmp_path / "test.env"
    env_path.write_text("ALPACA_API_KEY=fake-key\nALPACA_SECRET_KEY=fake-secret\n")
    assert load_api_keys(env_path) == ("fake-key", "fake-secret")


@pytest.mark.usefixtures("empty_environment")
@pytest.mark.parametrize(
    ("env_text", "missing_name"),
    [
        ("ALPACA_SECRET_KEY=fake-value\n", "ALPACA_API_KEY"),
        ("ALPACA_API_KEY=fake-value\n", "ALPACA_SECRET_KEY"),
        ("ALPACA_API_KEY=fake-value\nALPACA_SECRET_KEY=\n", "ALPACA_SECRET_KEY"),
    ],
)
def test_missing_api_key_gives_error(tmp_path: Path, env_text: str, missing_name: str) -> None:
    """Check that a missing or empty key is named without showing the other key."""
    env_path = tmp_path / "test.env"
    env_path.write_text(env_text)
    with pytest.raises(ConfigError) as error_info:
        load_api_keys(env_path)
    assert missing_name in str(error_info.value)
    assert "fake-value" not in str(error_info.value)


@pytest.mark.usefixtures("empty_environment")
def test_env_file_with_wrong_encoding_gives_error(tmp_path: Path) -> None:
    """Check that a key file that is not UTF-8 text is reported."""
    env_path = tmp_path / "test.env"
    env_path.write_text("ALPACA_API_KEY=fake-key\n", encoding="utf-16")
    with pytest.raises(ConfigError, match="UTF-8"):
        load_api_keys(env_path)
