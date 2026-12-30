"""Tests for the download from Alpaca, with fake clients instead of the internet."""

import logging
import threading
import traceback
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from alpaca.common.exceptions import APIError
from alpaca.data.historical import CryptoHistoricalDataClient
from requests import Response
from requests.exceptions import (
    ChunkedEncodingError,
    ConnectionError,
    HTTPError,
    InvalidHeader,
    JSONDecodeError,
    Timeout,
)

from tradingbot.config import ALLOWED_BAR_SIZES
from tradingbot.feeds.alpaca_download import (
    TIME_FRAMES,
    DownloadError,
    add_time_limit,
    create_data_client,
    create_trading_client,
    download_bars,
    get_instrument,
    split_into_blocks,
)
from tradingbot.models import Bar, Instrument

FAKE_KEY = "fake-key-123"
BITCOIN = Instrument("BTC/USD", "alpaca", Decimal("0.001"), Decimal("0.000000001"))
BITCOIN_ASSET = {
    "class": "crypto",
    "symbol": "BTC/USD",
    "price_increment": "0.001",
    "min_trade_increment": "0.000000001",
}


class FakeTradingClient:
    """Give back one prepared asset or raise one prepared error."""

    def __init__(self, answer: dict | Exception) -> None:
        """Remember the answer."""
        self.answer = answer
        self.requested_symbol = ""

    def get_asset(self, symbol: str) -> dict:
        """Act like the real method, without the internet."""
        self.requested_symbol = symbol
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class FakeDataClient:
    """Give back one prepared list of bars, or raise an error, for each request."""

    def __init__(self, answers: list) -> None:
        """Remember the answers and start with no requests."""
        self.answers = answers
        self.requests = []

    def get_crypto_bars(self, request: object) -> dict:
        """Act like the real method, without the internet."""
        answer = self.answers[len(self.requests)]
        self.requests.append(request)
        if isinstance(answer, Exception):
            raise answer
        # The real answer does not contain the symbol when there are no bars.
        if answer == []:
            return {}
        return {"BTC/USD": answer}


class FakeRateLimiter:
    """Count the calls instead of waiting."""

    def __init__(self) -> None:
        """Start with no calls."""
        self.wait_count = 0

    def wait(self) -> None:
        """Count one call."""
        self.wait_count += 1


class SilentHandler(BaseHTTPRequestHandler):
    """Act like a server that stops answering."""

    # Tests change this to stop in the middle of an answer instead of before it.
    sends_first_part = False
    test_is_finished = threading.Event()

    def do_GET(self) -> None:
        """Send nothing or only the first part, and then wait for the end of the test."""
        if self.sends_first_part:
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            self.wfile.write(b"{")
        self.test_is_finished.wait(timeout=10)

    def log_message(self, *arguments: object) -> None:
        """Keep the test output free of server messages."""


@pytest.fixture
def silent_server_url() -> Iterator[str]:
    """Run a local server that stops answering and return its address."""
    SilentHandler.test_is_finished.clear()
    server = ThreadingHTTPServer(("127.0.0.1", 0), SilentHandler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    SilentHandler.test_is_finished.set()
    server.shutdown()
    thread.join()
    server.server_close()


def make_raw_bar(bar_time: str, close: float = 101) -> dict:
    """Create a raw bar with the given time and close price."""
    return {"t": bar_time, "o": 100, "h": 102, "l": 99, "c": close, "v": 0.5}


def make_api_error(status_code: int) -> APIError:
    """Create an Alpaca error whose text contains the fake key."""
    response = Response()
    response.status_code = status_code
    return APIError(f"error for {FAKE_KEY}", HTTPError(response=response))


def run_download(client: FakeDataClient, start: date, end: date) -> list[Bar]:
    """Download all bars of a period with a fake client."""
    return list(download_bars(client, BITCOIN, "1Min", start, end, FakeRateLimiter()))


def check_error(error: DownloadError, expected_text: str) -> None:
    """Check the message and that the key is not in the complete error output."""
    assert expected_text in str(error)
    assert FAKE_KEY not in "".join(traceback.format_exception(error))


ERROR_CASES = [
    (ConnectionError(FAKE_KEY), "No connection"),
    (Timeout(FAKE_KEY), "did not answer in time"),
    (ChunkedEncodingError(FAKE_KEY), "No connection"),
    (InvalidHeader(FAKE_KEY), "API keys"),
    (make_api_error(401), "API keys"),
    (make_api_error(403), "API keys"),
    (make_api_error(404), "does not know the coin BTC/USD"),
    (make_api_error(500), "status code 500"),
    (JSONDecodeError(FAKE_KEY, "", 0), "cannot be read"),
]


def test_every_allowed_bar_size_has_a_time_frame() -> None:
    """Check that the settings and the download know the same bar sizes."""
    assert tuple(TIME_FRAMES) == ALLOWED_BAR_SIZES
    for bar_size, time_frame in TIME_FRAMES.items():
        assert time_frame.value == bar_size


def test_data_client_has_no_keys_and_gives_raw_data() -> None:
    """Check the settings of the client for past prices."""
    client = create_data_client()
    assert client._api_key is None
    assert client._use_raw_data is True
    assert client._session.get_adapter(client._base_url).timeout_seconds == 30


def test_trading_client_uses_the_paper_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check that the client for the account never uses real money."""
    monkeypatch.setenv("ALPACA_API_KEY", FAKE_KEY)
    monkeypatch.setenv("ALPACA_SECRET_KEY", "fake-secret")
    client = create_trading_client(tmp_path / "missing.env")
    assert client._api_key == FAKE_KEY
    assert client._use_raw_data is True
    assert client._base_url == "https://paper-api.alpaca.markets"
    assert client._session.get_adapter(client._base_url).timeout_seconds == 30


@pytest.mark.parametrize("sends_first_part", [False, True])
def test_silent_server_gives_timeout_error(
    silent_server_url: str, monkeypatch: pytest.MonkeyPatch, sends_first_part: bool
) -> None:
    """Check that the download stops when the server stops before or during its answer."""
    monkeypatch.setattr(SilentHandler, "sends_first_part", sends_first_part)
    client = CryptoHistoricalDataClient(raw_data=True, url_override=silent_server_url)
    add_time_limit(client, 0.2)
    with pytest.raises(DownloadError, match="did not answer in time"):
        run_download(client, date(2025, 11, 1), date(2025, 11, 2))


def test_instrument_is_read() -> None:
    """Check the steps of the coin and the symbol that is sent."""
    client = FakeTradingClient(BITCOIN_ASSET)
    assert get_instrument(client, "BTC/USD") == BITCOIN
    assert client.requested_symbol == "BTC%2FUSD"


@pytest.mark.parametrize("change", [{"class": "us_equity"}, {"symbol": "ETH/USD"}])
def test_other_asset_gives_error(change: dict) -> None:
    """Check that a stock or another coin is not accepted."""
    client = FakeTradingClient(BITCOIN_ASSET | change)
    with pytest.raises(DownloadError, match="does not know the coin BTC/USD"):
        get_instrument(client, "BTC/USD")


@pytest.mark.parametrize("name", ["price_increment", "min_trade_increment"])
@pytest.mark.parametrize("bad_step", [None, "abc", "0", "nan"])
def test_wrong_step_gives_error(name: str, bad_step: str | None) -> None:
    """Check that both steps must be numbers above zero."""
    client = FakeTradingClient(BITCOIN_ASSET | {name: bad_step})
    with pytest.raises(DownloadError, match=f"no valid {name} for BTC/USD"):
        get_instrument(client, "BTC/USD")


@pytest.mark.parametrize(("error", "expected_text"), ERROR_CASES)
def test_instrument_errors_are_clear(error: Exception, expected_text: str) -> None:
    """Check the message for each kind of error when reading the coin."""
    with pytest.raises(DownloadError) as error_info:
        get_instrument(FakeTradingClient(error), "BTC/USD")
    check_error(error_info.value, expected_text)


@pytest.mark.parametrize(("error", "expected_text"), ERROR_CASES)
def test_download_errors_are_clear(error: Exception, expected_text: str) -> None:
    """Check the message for each kind of error when downloading bars."""
    with pytest.raises(DownloadError) as error_info:
        run_download(FakeDataClient([error]), date(2025, 11, 1), date(2025, 11, 2))
    check_error(error_info.value, expected_text)


@pytest.mark.parametrize(("end", "block_count"), [(date(2025, 11, 11), 2), (date(2025, 11, 13), 3)])
def test_blocks_cover_the_period_without_gaps(end: date, block_count: int) -> None:
    """Check the first start, the last end, and that each block follows the one before."""
    blocks = split_into_blocks(date(2025, 11, 1), end)
    assert len(blocks) == block_count
    expected_start = datetime(2025, 11, 1, tzinfo=UTC)
    for block_start, block_end in blocks:
        assert block_start == expected_start
        assert block_start < block_end < block_start + timedelta(days=5)
        expected_start = block_end + timedelta(seconds=1)
    assert expected_start == datetime(end.year, end.month, end.day, tzinfo=UTC)


def test_each_block_is_requested_after_waiting() -> None:
    """Check the requested times and that the rate limiter is used for each block."""
    client = FakeDataClient([[], []])
    limiter = FakeRateLimiter()
    list(download_bars(client, BITCOIN, "1Hour", date(2025, 11, 1), date(2025, 11, 8), limiter))
    assert limiter.wait_count == 2
    # The Alpaca library stores the UTC times without a time zone.
    assert client.requests[0].start == datetime(2025, 11, 1)
    assert client.requests[0].end == datetime(2025, 11, 5, 23, 59, 59)
    assert client.requests[1].start == datetime(2025, 11, 6)
    assert client.requests[1].end == datetime(2025, 11, 7, 23, 59, 59)
    assert client.requests[0].timeframe.value == "1Hour"


def test_broken_bars_are_skipped_and_logged(caplog: pytest.LogCaptureFixture) -> None:
    """Check that good bars keep their order across two blocks and broken ones are logged."""
    first_block = [
        make_raw_bar("2025-11-05T23:58:00Z", close=1),
        make_raw_bar("2025-11-05T23:59:00Z", close=0),
        make_raw_bar("2025-11-05T23:59:00Z", close=2),
    ]
    second_block = [
        make_raw_bar("2025-11-05T23:59:00Z", close=9),
        make_raw_bar("2025-11-06T00:00:00Z", close=3),
    ]
    client = FakeDataClient([first_block, second_block])
    bars = run_download(client, date(2025, 11, 1), date(2025, 11, 8))
    assert [bar.close for bar in bars] == [1000, 2000, 3000]
    assert caplog.messages == [
        "Skipped the bar at 2025-11-05T23:59:00Z: the close price is zero or below",
        "Skipped the bar at 2025-11-05T23:59:00Z: it has the same time as the last bar",
    ]
    assert caplog.records[0].levelno == logging.WARNING


def test_empty_block_does_not_stop_the_download(caplog: pytest.LogCaptureFixture) -> None:
    """Check that an empty block is logged and the next block is still used."""
    client = FakeDataClient([[], [make_raw_bar("2025-11-06T00:00:00Z")]])
    bars = run_download(client, date(2025, 11, 1), date(2025, 11, 8))
    assert len(bars) == 1
    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.WARNING
    assert "no bars from 2025-11-01" in caplog.messages[0]


def test_progress_is_logged_once_per_month(caplog: pytest.LogCaptureFixture) -> None:
    """Check that there is one line for each finished month, also at the end of the year."""
    caplog.set_level(logging.INFO, logger="tradingbot")
    start, end = date(2025, 11, 1), date(2026, 1, 1)
    answers = []
    for block_start, _ in split_into_blocks(start, end):
        answers.append([make_raw_bar(block_start.isoformat())])
    run_download(FakeDataClient(answers), start, end)
    assert caplog.messages == ["Finished downloading 2025-11", "Finished downloading 2025-12"]
