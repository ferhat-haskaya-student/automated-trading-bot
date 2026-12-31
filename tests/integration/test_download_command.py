"""Tests for the complete download command, with fake clients instead of the internet."""

import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from requests import Session
from requests.exceptions import ConnectionError

from tradingbot.cli import main
from tradingbot.feeds import alpaca_download
from tradingbot.storage import read_bars, read_instrument

EXAMPLE_PATH = Path(__file__).parents[2] / "settings.example.toml"
HISTORY_PATH = Path("data/history/alpaca/BTC-USD_1Min.parquet")
FAKE_KEY = "fake-key-123"
FAKE_SECRET = "fake-secret-456"


class FakeTradingClient:
    """Know only the coin BTC/USD."""

    def __init__(self, **options: object) -> None:
        """Accept the same options as the real client."""
        self._session = Session()

    def get_asset(self, symbol: str) -> dict:
        """Return the details of the coin."""
        return {
            "class": "crypto",
            "symbol": "BTC/USD",
            "price_increment": "0.001",
            "min_trade_increment": "0.000000001",
        }


class FakeDataClient:
    """Give back one bar per minute, or raise an error in the second block."""

    # Tests change these values to get another answer.
    has_bars = True
    second_block_error: BaseException | None = None

    def __init__(self, **options: object) -> None:
        """Accept the same options as the real client."""
        self._session = Session()
        self.request_count = 0

    def get_crypto_bars(self, request: object) -> dict:
        """Return the bars between the start and the end of the request."""
        self.request_count += 1
        if self.request_count == 2 and self.second_block_error is not None:
            raise self.second_block_error
        if not self.has_bars:
            return {}
        raw_bars = []
        bar_time = request.start.replace(tzinfo=UTC)
        while bar_time <= request.end.replace(tzinfo=UTC):
            raw_bars.append(make_raw_bar(bar_time))
            bar_time += timedelta(minutes=1)
        return {"BTC/USD": raw_bars}


def make_raw_bar(bar_time: datetime) -> dict:
    """Create a raw bar, which is broken at 03:00 on the first day."""
    close = 100.5
    if bar_time == datetime(2025, 11, 1, 3, tzinfo=UTC):
        close = 0
    return {"t": bar_time.isoformat(), "o": 100, "h": 102, "l": 99, "c": close, "v": 0}


@pytest.fixture(autouse=True)
def project_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Prepare a folder with settings, fake keys, and fake clients."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["tradingbot", "download"])
    monkeypatch.setattr(alpaca_download, "TradingClient", FakeTradingClient)
    monkeypatch.setattr(alpaca_download, "CryptoHistoricalDataClient", FakeDataClient)
    for name in ["ALPACA_API_KEY", "ALPACA_SECRET_KEY"]:
        # Setting the key first makes pytest clean it up after the test.
        monkeypatch.setenv(name, "temporary")
        monkeypatch.delenv(name)
    write_settings("2025-11-08")
    Path(".env").write_text(f"ALPACA_API_KEY={FAKE_KEY}\nALPACA_SECRET_KEY={FAKE_SECRET}\n")
    yield tmp_path
    close_log_files()


def write_settings(end: str) -> None:
    """Write settings with the dates from 2025-11-01 to the given end date."""
    text = EXAMPLE_PATH.read_text(encoding="utf-8")
    # The download must save 1-minute bars, although the strategy trades on longer bars.
    text = text.replace('bar_size = "1Min"', 'bar_size = "1Hour"')
    text = text.replace('end = "2026-11-01"', f'end = "{end}"')
    Path("settings.toml").write_text(text, encoding="utf-8")


def close_log_files() -> None:
    """Close the log file, because Windows cannot delete open files."""
    logger = logging.getLogger("tradingbot")
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.setLevel(logging.NOTSET)


def read_log() -> str:
    """Return the text of all log files."""
    text = ""
    for log_path in sorted(Path("data/logs").glob("*.log")):
        text += log_path.read_text(encoding="utf-8")
    return text


def check_failed_command(expected_text: str) -> None:
    """Run the command and check for exit code 1 and one clear line in the log."""
    assert main() == 1
    log_text = read_log()
    assert expected_text in log_text.splitlines()[-1]
    assert "Traceback" not in log_text
    assert not HISTORY_PATH.exists()


def test_download_saves_bars_and_prints_summary(capsys: pytest.CaptureFixture[str]) -> None:
    """Check the file, the summary, the log, and the exit code of a good download."""
    assert main() == 0
    bars = list(read_bars(HISTORY_PATH))
    assert len(bars) == 10079
    assert bars[0].time == datetime(2025, 11, 1, tzinfo=UTC)
    assert bars[-1].time == datetime(2025, 11, 7, 23, 59, tzinfo=UTC)
    assert bars[0].close == 100500
    assert read_instrument(HISTORY_PATH).symbol == "BTC/USD"
    assert capsys.readouterr().out.splitlines() == [
        "Download finished",
        "Coin:         BTC/USD",
        "Bar size:     1Min",
        "Dates:        2025-11-01 to 2025-11-08 (not included)",
        "Bars saved:   10079",
        "Bars missing: 1 of 10080",
        f"File:         {HISTORY_PATH}",
    ]
    assert "Skipped the bar at 2025-11-01T03:00:00+00:00" in read_log()


def test_missing_settings_file_gives_error() -> None:
    """Check that the message says which file to copy."""
    Path("settings.toml").unlink()
    check_failed_command("Copy settings.example.toml to settings.toml")


def test_end_date_after_today_gives_error() -> None:
    """Check that tomorrow is refused as the end date."""
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    write_settings(tomorrow.isoformat())
    check_failed_command("must not be after today (UTC)")


def test_end_date_of_today_is_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Check that today passes the date check and the download starts."""
    write_settings(datetime.now(UTC).date().isoformat())
    monkeypatch.setattr(FakeDataClient, "second_block_error", ConnectionError())
    check_failed_command("No connection to Alpaca")


def test_missing_keys_give_error() -> None:
    """Check that a missing key file is reported."""
    Path(".env").unlink()
    check_failed_command("ALPACA_API_KEY is missing")


def test_lost_connection_gives_error_without_keys(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check that a lost connection leaves no file and shows no key."""
    monkeypatch.setattr(FakeDataClient, "second_block_error", ConnectionError(FAKE_KEY))
    check_failed_command("No connection to Alpaca")
    assert list(HISTORY_PATH.parent.iterdir()) == []
    output = capsys.readouterr()
    for key in [FAKE_KEY, FAKE_SECRET]:
        assert key not in read_log() + output.out + output.err


def test_period_without_bars_gives_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Check that no file is created when Alpaca has no bars."""
    monkeypatch.setattr(FakeDataClient, "has_bars", False)
    check_failed_command("There are no bars to save for BTC/USD")


def test_unexpected_error_is_logged_with_traceback(monkeypatch: pytest.MonkeyPatch) -> None:
    """Check that the details of an unknown error are in the log."""
    monkeypatch.setattr(FakeDataClient, "second_block_error", RuntimeError("strange problem"))
    assert main() == 1
    assert "Traceback" in read_log()
    assert "RuntimeError: strange problem" in read_log()


def test_ctrl_c_stops_and_keeps_the_old_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """Check that stopping leaves the old file unchanged and no temporary file."""
    assert main() == 0
    old_content = HISTORY_PATH.read_bytes()
    monkeypatch.setattr(FakeDataClient, "second_block_error", KeyboardInterrupt())
    assert main() == 1
    assert "The download was stopped" in read_log().splitlines()[-1]
    assert "Traceback" not in read_log()
    assert HISTORY_PATH.read_bytes() == old_content
    assert list(HISTORY_PATH.parent.iterdir()) == [HISTORY_PATH]
