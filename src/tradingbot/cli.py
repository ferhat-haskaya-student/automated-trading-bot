"""Command line interface for the trading bot."""

import argparse
import logging
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

from tradingbot import __version__
from tradingbot.backtest import run_backtest
from tradingbot.config import BAR_LENGTHS, ConfigError, Settings, load_settings
from tradingbot.feeds.alpaca_download import (
    DownloadError,
    create_data_client,
    create_trading_client,
    download_bars,
    get_instrument,
)
from tradingbot.logging_setup import setup_logging
from tradingbot.optimizer import optimize, test_current_settings
from tradingbot.optimizer_report import (
    create_optimizer_report,
    format_optimizer_report,
    save_optimizer_report,
)
from tradingbot.ratelimit import RateLimiter
from tradingbot.report import (
    create_report,
    find_trades,
    format_report,
    read_run_data,
    read_used_prices,
    save_report,
)
from tradingbot.storage import StorageError, get_history_path, save_bars

# These paths start in the folder where the command is run.
SETTINGS_PATH = Path("settings.toml")
ENV_PATH = Path(".env")
DATA_FOLDER = Path("data")
LOG_FOLDER = DATA_FOLDER / "logs"
DATABASE_PATH = DATA_FOLDER / "trades.db"
REPORT_FOLDER = Path("reports")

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
    commands.add_parser("backtest", help="test the strategy on saved prices and save a report")
    commands.add_parser("optimize", help="search for better windows on saved prices")
    return parser


def main() -> int:
    """Run the chosen command and return the exit code."""
    parser = build_parser()
    # With --version, parse_args prints the version and exits, so the help is not printed.
    arguments = parser.parse_args()
    if arguments.command == "download":
        return run_command(arguments.command, download_prices)
    if arguments.command == "backtest":
        return run_command(arguments.command, backtest_strategy)
    if arguments.command == "optimize":
        # This name is used in the message after Ctrl+C.
        return run_command("optimizer", optimize_strategy)
    parser.print_help()
    return 0


def run_command(name: str, action: Callable[[], None]) -> int:
    """Run the function of a command, log any error, and return the exit code."""
    setup_logging(LOG_FOLDER)
    try:
        action()
    except (ConfigError, DownloadError, StorageError) as error:
        logger.error("%s", error)
        return 1
    except KeyboardInterrupt:
        logger.warning("The %s was stopped before it was finished", name)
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


def backtest_strategy() -> None:
    """Run a backtest with the settings, print the report, and save it."""
    settings = load_settings(SETTINGS_PATH)
    run_id = run_backtest(settings, DATA_FOLDER, DATABASE_PATH)
    run_data = read_run_data(DATABASE_PATH, DATA_FOLDER, run_id)
    trades = find_trades(run_data.fills)
    report = create_report(run_data, trades)
    report_path, trades_path = save_report(report, trades, REPORT_FOLDER)
    print(format_report(report))
    print(f"Report file:        {report_path}")
    print(f"Trades file:        {trades_path}")


def optimize_strategy() -> None:
    """Search for the best windows, print the report, and save it."""
    run_time = datetime.now(UTC)
    # Unlike the clock time, this counter is not changed when the clock is corrected.
    start_seconds = time.monotonic()
    settings = load_settings(SETTINGS_PATH)
    market = settings.market
    history_path = get_history_path(DATA_FOLDER, market.source, market.symbol, market.bar_size)
    round_results = optimize(settings, DATA_FOLDER)
    rounds = [result.round for result in round_results]
    current_result = test_current_settings(settings, history_path, rounds)
    prices = read_used_prices(history_path, rounds[0].test_start, rounds[-1].test_end)
    report = create_optimizer_report(settings, round_results, current_result, prices)
    report_path, rounds_path = save_optimizer_report(report, REPORT_FOLDER, run_time)
    print(format_optimizer_report(report))
    print(f"Report file:         {report_path}")
    print(f"Rounds file:         {rounds_path}")
    print(f"Time taken:          {format_duration(time.monotonic() - start_seconds)}")


def format_duration(seconds: float) -> str:
    """Return a duration such as 2 min 5 s."""
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s"
