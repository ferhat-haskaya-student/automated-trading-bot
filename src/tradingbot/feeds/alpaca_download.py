"""Download past crypto prices from Alpaca."""

import logging
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote

from alpaca.common.exceptions import APIError
from alpaca.data.historical import CryptoHistoricalDataClient
from alpaca.data.requests import CryptoBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
from alpaca.trading.client import TradingClient
from requests.exceptions import (
    ChunkedEncodingError,
    ConnectionError,
    InvalidHeader,
    RequestException,
    Timeout,
)

from tradingbot.config import SUPPORTED_SOURCE, load_api_keys
from tradingbot.feeds.bar_checks import convert_bar, find_problem
from tradingbot.models import Bar, Instrument
from tradingbot.numbers import to_decimal
from tradingbot.ratelimit import RateLimiter

logger = logging.getLogger(__name__)

# Alpaca sends at most 10000 bars per answer, and 5 days have 7200 bars of one minute.
BLOCK_LENGTH = timedelta(days=5)
ONE_SECOND = timedelta(seconds=1)

TIME_FRAMES = {
    "1Min": TimeFrame(1, TimeFrameUnit.Minute),
    "5Min": TimeFrame(5, TimeFrameUnit.Minute),
    "15Min": TimeFrame(15, TimeFrameUnit.Minute),
    "1Hour": TimeFrame(1, TimeFrameUnit.Hour),
    "1Day": TimeFrame(1, TimeFrameUnit.Day),
}

CONNECTION_ERRORS = (ConnectionError, Timeout, ChunkedEncodingError)
# These errors appear when a key contains characters that cannot be sent.
KEY_FORMAT_ERRORS = (InvalidHeader, UnicodeEncodeError)
# The Alpaca library raises ValueError when it does not understand an answer.
REQUEST_ERRORS = (APIError, RequestException, ValueError)


class DownloadError(Exception):
    """A problem while getting data from Alpaca."""


def create_data_client() -> CryptoHistoricalDataClient:
    """Create the client for past prices, which works without keys."""
    return CryptoHistoricalDataClient(raw_data=True)


def create_trading_client(env_path: Path) -> TradingClient:
    """Create the client for the paper trading account."""
    api_key, secret_key = load_api_keys(env_path)
    return TradingClient(api_key=api_key, secret_key=secret_key, paper=True, raw_data=True)


def get_instrument(client: TradingClient, symbol: str) -> Instrument:
    """Read the price step and the amount step of a coin from Alpaca."""
    try:
        # The slash would split the web address, so BTC/USD is sent as BTC%2FUSD.
        asset = client.get_asset(quote(symbol, safe=""))
    except REQUEST_ERRORS as error:
        # "from None" hides the original error, because it can hold the keys.
        raise create_download_error(error, symbol) from None
    # Alpaca also finds stocks, and it finds BTC/USD when the slash is missing.
    if asset.get("class") != "crypto" or asset.get("symbol") != symbol:
        raise create_unknown_coin_error(symbol)
    return Instrument(
        symbol=symbol,
        source=SUPPORTED_SOURCE,
        price_step=read_step(asset, "price_increment", symbol),
        amount_step=read_step(asset, "min_trade_increment", symbol),
    )


def read_step(asset: dict, name: str, symbol: str) -> Decimal:
    """Return one step of a coin and check that it is above zero."""
    try:
        step = to_decimal(asset.get(name))
    except (InvalidOperation, ValueError):
        raise DownloadError(f"Alpaca sent no valid {name} for {symbol}") from None
    if step <= 0:
        raise DownloadError(f"Alpaca sent no valid {name} for {symbol}")
    return step


def split_into_blocks(start: date, end: date) -> list[tuple[datetime, datetime]]:
    """Split the dates into blocks of 5 days in UTC, without the end date."""
    blocks = []
    block_start = datetime.combine(start, time(), tzinfo=UTC)
    period_end = datetime.combine(end, time(), tzinfo=UTC)
    while block_start < period_end:
        next_start = min(block_start + BLOCK_LENGTH, period_end)
        # Alpaca includes the end time, so without this one bar would come twice.
        blocks.append((block_start, next_start - ONE_SECOND))
        block_start = next_start
    return blocks


def download_bars(
    client: CryptoHistoricalDataClient,
    instrument: Instrument,
    bar_size: str,
    start: date,
    end: date,
    rate_limiter: RateLimiter,
) -> Iterator[Bar]:
    """Download the bars block by block and give back the good ones."""
    last_time = None
    for block_start, block_end in split_into_blocks(start, end):
        rate_limiter.wait()
        raw_bars = request_block(client, instrument.symbol, bar_size, block_start, block_end)
        if len(raw_bars) == 0:
            logger.warning("Alpaca has no bars from %s to %s", block_start, block_end)
        for raw_bar in raw_bars:
            problem = find_problem(raw_bar, last_time)
            if problem is not None:
                logger.warning("Skipped the bar at %s: %s", raw_bar.get("t"), problem)
                continue
            bar = convert_bar(raw_bar, instrument)
            last_time = bar.time
            yield bar
        log_finished_month(block_start, block_end)


def request_block(
    client: CryptoHistoricalDataClient,
    symbol: str,
    bar_size: str,
    block_start: datetime,
    block_end: datetime,
) -> list[dict]:
    """Request the raw bars of one block from Alpaca."""
    request = CryptoBarsRequest(
        symbol_or_symbols=symbol,
        timeframe=TIME_FRAMES[bar_size],
        start=block_start,
        end=block_end,
    )
    try:
        answer = client.get_crypto_bars(request)
    except REQUEST_ERRORS as error:
        raise create_download_error(error, symbol) from None
    # The symbol is missing in the answer when there are no bars.
    return answer.get(symbol, [])


def log_finished_month(block_start: datetime, block_end: datetime) -> None:
    """Log the progress if a month ends inside or right after this block."""
    next_start = block_end + ONE_SECOND
    if next_start.month != block_start.month:
        logger.info("Finished downloading %s", block_start.strftime("%Y-%m"))


def create_download_error(error: Exception, symbol: str) -> DownloadError:
    """Turn an error from the Alpaca library into a clear message without keys."""
    if isinstance(error, CONNECTION_ERRORS):
        return DownloadError("No connection to Alpaca. Check the internet and try again")
    if isinstance(error, KEY_FORMAT_ERRORS):
        return create_wrong_keys_error()
    if not isinstance(error, APIError):
        return DownloadError("Alpaca sent an answer that cannot be read")
    if error.status_code in (401, 403):
        return create_wrong_keys_error()
    if error.status_code == 404:
        return create_unknown_coin_error(symbol)
    # Only the status code is shown, because the full error can hold the keys.
    return DownloadError(f"Alpaca refused the request with status code {error.status_code}")


def create_wrong_keys_error() -> DownloadError:
    """Create the error for wrong API keys."""
    return DownloadError("Alpaca did not accept the API keys. Check the paper keys in .env")


def create_unknown_coin_error(symbol: str) -> DownloadError:
    """Create the error for a coin that Alpaca does not have."""
    return DownloadError(f"Alpaca does not know the coin {symbol}. Write it like BTC/USD")
