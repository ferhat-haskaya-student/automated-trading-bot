"""Run a backtest with saved prices and save its result."""

import json
import os
import subprocess
from dataclasses import asdict
from pathlib import Path

from tradingbot.brokers.simulated import SimulatedBroker
from tradingbot.config import BAR_LENGTHS, SAVED_BAR_SIZE, Settings
from tradingbot.engine import Engine
from tradingbot.feeds.history import HistoryFeed
from tradingbot.recorders.sqlite import SqliteRecorder
from tradingbot.risk import RiskManager
from tradingbot.storage import calculate_file_hash, get_history_path
from tradingbot.strategies.ma_crossover import MACrossover

UNKNOWN_COMMIT = "unknown"
GIT_TIMEOUT_SECONDS = 10


def run_backtest(settings: Settings, data_folder: Path, database_path: Path) -> int:
    """Run a backtest, save it in the database, and return its run ID."""
    market = settings.market
    history_path = get_history_path(data_folder, market.source, market.symbol, SAVED_BAR_SIZE)
    bar_length = BAR_LENGTHS[market.bar_size]
    feed = HistoryFeed(history_path, settings.backtest.start, settings.backtest.end, bar_length)
    recorder = SqliteRecorder(database_path, feed.instrument)
    try:
        run_id = recorder.start_run(
            mode="backtest",
            strategy=settings.strategy.name,
            bar_size=market.bar_size,
            settings=settings_to_json(settings),
            data_hash=calculate_file_hash(history_path),
            git_commit=get_git_commit(),
        )
        create_engine(settings, feed, recorder).run()
        recorder.end_run()
    finally:
        recorder.close()
    return run_id


def create_engine(settings: Settings, feed: HistoryFeed, recorder: SqliteRecorder) -> Engine:
    """Build the engine with all parts of a backtest."""
    instrument = feed.instrument
    return Engine(
        feed=feed,
        strategy=MACrossover(settings.strategy.short_window, settings.strategy.long_window),
        strategy_name=settings.strategy.name,
        risk_manager=RiskManager(instrument, settings.risk),
        broker=SimulatedBroker(
            instrument, settings.backtest.initial_cash, settings.fees.alpaca, settings.risk
        ),
        recorder=recorder,
    )


def settings_to_json(settings: Settings) -> str:
    """Return all settings as JSON text."""
    # JSON has no Decimal and no dates, so default=str saves them as text.
    return json.dumps(asdict(settings), default=str)


def get_git_commit() -> str:
    """Return the commit of the running code, or "unknown"."""
    # The Docker image has no git, so its commit comes from an environment variable.
    commit = os.environ.get("GIT_COMMIT", "").strip()
    if commit not in ("", UNKNOWN_COMMIT):
        return commit
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=True,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        # Git is missing, did not answer in time, or the folder has no commits.
        return UNKNOWN_COMMIT
    return result.stdout.strip()
