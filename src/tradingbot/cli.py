"""Command line interface for the trading bot."""

import argparse
import logging
from datetime import UTC, date, datetime
from pathlib import Path

from tradingbot import __version__
from tradingbot.config import BAR_LENGTHS, ConfigError, Settings, load_settings
from tradingbot.feeds.alpaca_download import (
    DownloadError,
    create_data_client,
    create_trading_client,
    download_bars,
    get_instrument,
)
from tradingbot.logging_setup import setup_logging
from tradingbot.ratelimit import RateLimiter
from tradingbot.storage import StorageError, get_history_path, save_bars

# These paths start in the folder where the command is run.
SETTINGS_PATH = Path("settings.toml")
ENV_PATH = Path(".env")
DATA_FOLDER = Path("data")
LOG_FOLDER = DATA_FOLDER / "logs"

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    """Create the parser that reads the command line options."""
    parser = argparse.ArgumentParser(
        prog="tradingbot",
        description="Automated crypto trading bot for backtesting and paper trading.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", title="commands")
    commands.add_parser("download", help="download past prices and save them to a file")
    return parser


def main() -> int:
    """Run the chosen command and return the exit code."""
    parser = build_parser()
    # With --version, parse_args prints the version and exits, so the help is not printed.
    arguments = parser.parse_args()
    if arguments.command == "download":
        return run_download()
    parser.print_help()
    return 0


def run_download() -> int:
    """Run the download, log any error, and return the exit code."""
    setup_logging(LOG_FOLDER)
    try:
        download_prices()
    except (ConfigError, DownloadError, StorageError) as error:
        logger.error("%s", error)
        return 1
    except KeyboardInterrupt:
        logger.warning("The download was stopped before it was finished")
        return 1
    except Exception:
        logger.exception("Unexpected error")
        return 1
    return 0


def download_prices() -> None:
    """Download the bars from the settings, save them, and print a summary."""
    settings = load_settings(SETTINGS_PATH)
    check_end_date(settings.backtest.end)
    path = get_history_path(
        DATA_FOLDER, settings.market.source, settings.market.symbol, settings.market.bar_size
    )
    saved_count = download_to_file(settings, path)
    print_summary(settings, saved_count, path)


def check_end_date(end: date) -> None:
    """Refuse an end date after today, because future prices do not exist yet."""
    today = datetime.now(UTC).date()
    if end > today:
        raise ConfigError(f"backtest.end is {end}, but it must not be after today (UTC), {today}")


def download_to_file(settings: Settings, path: Path) -> int:
    """Download the bars into the file and return how many were saved."""
    instrument = get_instrument(create_trading_client(ENV_PATH), settings.market.symbol)
    bars = download_bars(
        create_data_client(),
        instrument,
        settings.market.bar_size,
        settings.backtest.start,
        settings.backtest.end,
        RateLimiter(settings.alpaca.max_requests_per_minute),
    )
    return save_bars(path, instrument, settings.market.bar_size, bars)


def count_complete_bars(settings: Settings) -> int:
    """Return how many bars the period has when none is missing."""
    period = settings.backtest.end - settings.backtest.start
    return period // BAR_LENGTHS[settings.market.bar_size]


def print_summary(settings: Settings, saved_count: int, path: Path) -> None:
    """Print the result of the download."""
    complete_count = count_complete_bars(settings)
    print("Download finished")
    print(f"Coin:         {settings.market.symbol}")
    print(f"Bar size:     {settings.market.bar_size}")
    print(f"Dates:        {settings.backtest.start} to {settings.backtest.end} (not included)")
    print(f"Bars saved:   {saved_count}")
    print(f"Bars missing: {complete_count - saved_count} of {complete_count}")
    print(f"File:         {path}")
