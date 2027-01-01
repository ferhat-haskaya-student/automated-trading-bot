"""Search for the best bar size and windows with walk-forward validation."""

import logging
import multiprocessing
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import repeat
from pathlib import Path

from tradingbot.brokers.simulated import SimulatedBroker
from tradingbot.config import (
    BAR_LENGTHS,
    SAVED_BAR_SIZE,
    ConfigError,
    OptimizerSettings,
    Settings,
)
from tradingbot.engine import Engine
from tradingbot.feeds.bar_builder import build_longer_bars
from tradingbot.feeds.history import HistoryFeed
from tradingbot.feeds.memory import MemoryFeed
from tradingbot.models import Bar, Fill, Instrument, Side
from tradingbot.recorders.memory import MemoryRecorder
from tradingbot.risk import RiskManager
from tradingbot.storage import get_history_path
from tradingbot.strategies.ma_crossover import MACrossover

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Combination:
    """A bar size with the lengths of the short and the long moving average."""

    bar_size: str
    short_window: int
    long_window: int


@dataclass(frozen=True)
class Round:
    """The dates of one round. The training ends where the test starts."""

    number: int
    train_start: date
    test_start: date
    # This day is not included in the test.
    test_end: date


@dataclass(frozen=True)
class CombinationResult:
    """The result of trading with one combination."""

    combination: Combination
    end_value: Decimal
    finished_trades: int


@dataclass(frozen=True)
class RoundResult:
    """The best combination of one round and the result of its test."""

    round: Round
    # The result of the training, or None if no combination had enough trades.
    best: CombinationResult | None
    # The best combination is also kept when the bot stayed out and did not trade in the test.
    traded: bool
    start_value: Decimal
    end_value: Decimal
    test_trades: int


def optimize(settings: Settings, data_folder: Path) -> list[RoundResult]:
    """Train and test all rounds and return their results."""
    market = settings.market
    history_path = get_history_path(data_folder, market.source, market.symbol, SAVED_BAR_SIZE)
    # Ranges without a valid combination should give an error before any worker process starts.
    create_combinations(settings.optimizer)
    rounds = create_rounds(
        settings.backtest.start,
        settings.backtest.end,
        settings.optimizer.train_days,
        settings.optimizer.test_days,
    )
    trainings = train_all_rounds(settings, history_path, rounds)
    return test_all_rounds(settings, history_path, rounds, trainings)


def create_combinations(optimizer: OptimizerSettings) -> list[Combination]:
    """Return every bar size with all windows where the short one is smaller than the long one."""
    short_from, short_to, short_step = optimizer.short_range
    long_from, long_to, long_step = optimizer.long_range
    combinations = []
    for bar_size in optimizer.bar_sizes:
        # range() stops before its end, so 1 is added to include the last value.
        for short_window in range(short_from, short_to + 1, short_step):
            for long_window in range(long_from, long_to + 1, long_step):
                if short_window < long_window:
                    combinations.append(Combination(bar_size, short_window, long_window))
    if not combinations:
        raise ConfigError(
            "optimizer.short_range and optimizer.long_range give no pair where the short window "
            "is smaller than the long window"
        )
    return combinations


def create_rounds(start: date, end: date, train_days: int, test_days: int) -> list[Round]:
    """Split the dates into rounds and leave out a last round that is not complete."""
    needed_days = train_days + test_days
    available_days = (end - start).days
    if available_days < needed_days:
        raise ConfigError(
            f"The optimizer needs at least {needed_days} days (optimizer.train_days + "
            f"optimizer.test_days), but the backtest dates have only {available_days} days"
        )
    round_count = (available_days - train_days) // test_days
    rounds = []
    for index in range(round_count):
        train_start = start + timedelta(days=index * test_days)
        test_start = train_start + timedelta(days=train_days)
        test_end = test_start + timedelta(days=test_days)
        rounds.append(Round(index + 1, train_start, test_start, test_end))
    return rounds


def run_combination(
    settings: Settings,
    instrument: Instrument,
    bars: list[Bar],
    warmup_bars: list[Bar],
    combination: Combination,
    cash: Decimal,
) -> CombinationResult:
    """Trade the bars with one combination and return the result."""
    # The bars must already have the bar size of the combination.
    strategy = MACrossover(combination.short_window, combination.long_window)
    # The signals of these bars are ignored. They only fill the averages.
    for bar in warmup_bars:
        strategy.on_bar(bar)

    broker = SimulatedBroker(instrument, cash, settings.fees.alpaca, settings.risk)
    recorder = MemoryRecorder()
    engine = Engine(
        feed=MemoryFeed(instrument, bars),
        strategy=strategy,
        strategy_name=settings.strategy.name,
        risk_manager=RiskManager(instrument, settings.risk),
        broker=broker,
        recorder=recorder,
    )
    engine.run()
    return CombinationResult(combination, calculate_end_value(broker), count_sales(recorder.fills))


def calculate_end_value(broker: SimulatedBroker) -> Decimal:
    """Return the cash plus the value of held coins, as if they were sold with the fee."""
    account = broker.get_account()
    # The equity counts the held coins at the last close price, but without the fee of a sale.
    coin_value = account.equity - account.cash
    fee = coin_value * broker.fee_rate
    return account.cash + coin_value - fee


def count_sales(fills: list[Fill]) -> int:
    """Return the number of sales, because every sale finishes a trade."""
    sale_count = 0
    for fill in fills:
        if fill.side is Side.SELL:
            sale_count += 1
    return sale_count


def train_all_rounds(
    settings: Settings, history_path: Path, rounds: list[Round]
) -> list[list[CombinationResult]]:
    """Train the rounds in parallel and return the results in the order of the rounds."""
    # The rounds can be trained in parallel, because every training starts with the same initial
    # cash and reads only its own days. No training needs the result of another one.
    trainings = []
    with ProcessPoolExecutor(
        # Windows always starts new processes from zero ("spawn"). Using the same way on every
        # system avoids copying a process in which the Parquet library already has threads.
        mp_context=multiprocessing.get_context("spawn"),
        # The training tries many combinations, so messages about its single orders would fill the
        # terminal. The tests run in the main process and still log them.
        initializer=logging.disable,
        initargs=(logging.WARNING,),
    ) as executor:
        try:
            # repeat() gives the same settings and the same path to every round.
            results = executor.map(train_from_file, repeat(settings), repeat(history_path), rounds)
            for current_round, training in zip(rounds, results):
                trainings.append(training)
                logger.info("Trained round %d of %d", current_round.number, len(rounds))
        except KeyboardInterrupt:
            stop_worker_processes()
            raise
    return trainings


def stop_worker_processes() -> None:
    """Stop all worker processes without waiting for their results."""
    # "docker stop" reaches only the main process. Without this, the workers would finish their
    # rounds first, which can take longer than Docker waits before it kills the container.
    for process in multiprocessing.active_children():
        process.terminate()


def train_from_file(
    settings: Settings, history_path: Path, current_round: Round
) -> list[CombinationResult]:
    """Read the training days of one round and train on them, inside a worker process."""
    # A new process can only find functions at the top level of a module, so this is not inside
    # train_all_rounds. It gets the path and not the bars, so each process holds only the bars
    # of its own round, and no bars are copied between the processes.
    # The file is read only once, and the longer bars are built from the bars in memory.
    feed = create_feed(
        history_path, current_round.train_start, current_round.test_start, SAVED_BAR_SIZE
    )
    return train_round(settings, feed.instrument, list(feed.bars()))


def create_feed(history_path: Path, start: date, end: date, bar_size: str) -> HistoryFeed:
    """Create a feed that gives bars of the wanted size."""
    return HistoryFeed(history_path, start, end, BAR_LENGTHS[bar_size])


def train_round(
    settings: Settings, instrument: Instrument, saved_bars: list[Bar]
) -> list[CombinationResult]:
    """Run all combinations on the training days and return their results."""
    bars_by_size = build_bars_by_size(settings.optimizer.bar_sizes, saved_bars)
    cash = settings.backtest.initial_cash
    results = []
    for combination in create_combinations(settings.optimizer):
        bars = bars_by_size[combination.bar_size]
        results.append(run_combination(settings, instrument, bars, [], combination, cash))
    return results


def build_bars_by_size(bar_sizes: tuple[str, ...], saved_bars: list[Bar]) -> dict[str, list[Bar]]:
    """Build the bars of every size from the saved 1-minute bars."""
    bars_by_size = {}
    for bar_size in bar_sizes:
        if bar_size == SAVED_BAR_SIZE:
            bars_by_size[bar_size] = saved_bars
        else:
            bars_by_size[bar_size] = list(build_longer_bars(saved_bars, BAR_LENGTHS[bar_size]))
    return bars_by_size


def choose_best(results: list[CombinationResult], min_trades: int) -> CombinationResult | None:
    """Return the result with the highest end value, or None if none has enough trades."""
    best = None
    for result in results:
        if result.finished_trades < min_trades:
            continue
        # With equal values, the first one stays the best.
        if best is None or result.end_value > best.end_value:
            best = result
    return best


def should_trade(settings: Settings, best: CombinationResult | None) -> bool:
    """Decide whether to trade on the test days, using only the result of the training."""
    if best is None:
        return False
    if not settings.optimizer.can_stay_out:
        return True
    # Without a profit on the training days, keeping the money was at least as good as trading.
    return best.end_value > settings.backtest.initial_cash


def test_all_rounds(
    settings: Settings,
    history_path: Path,
    rounds: list[Round],
    trainings: list[list[CombinationResult]],
) -> list[RoundResult]:
    """Test the rounds one after the other and return their results."""
    # The tests cannot run in parallel, because each one starts with the cash that the test
    # before it had at its end.
    cash = settings.backtest.initial_cash
    round_results = []
    for current_round, training in zip(rounds, trainings):
        best = choose_best(training, settings.optimizer.min_trades)
        round_result = test_round(settings, history_path, current_round, best, cash)
        round_results.append(round_result)
        cash = round_result.end_value
    return round_results


def test_round(
    settings: Settings,
    history_path: Path,
    current_round: Round,
    best: CombinationResult | None,
    cash: Decimal,
) -> RoundResult:
    """Trade with the best combination on the test days, or stay out and keep the cash."""
    if not should_trade(settings, best):
        return RoundResult(current_round, best, False, cash, cash, 0)
    result = run_test_days(settings, history_path, current_round, best.combination, cash)
    return RoundResult(current_round, best, True, cash, result.end_value, result.finished_trades)


def test_current_settings(
    settings: Settings, history_path: Path, rounds: list[Round]
) -> CombinationResult:
    """Run the current bar size and windows on all test days in one go."""
    # The test days have no gaps, so they can be used like the test of one long round.
    long_round = replace(rounds[0], test_end=rounds[-1].test_end)
    strategy = settings.strategy
    combination = Combination(settings.market.bar_size, strategy.short_window, strategy.long_window)
    cash = settings.backtest.initial_cash
    return run_test_days(settings, history_path, long_round, combination, cash)


def run_test_days(
    settings: Settings,
    history_path: Path,
    current_round: Round,
    combination: Combination,
    cash: Decimal,
) -> CombinationResult:
    """Run a combination on the test days of a round, after a warm-up on the bars before them."""
    warmup_bars = read_warmup_bars(history_path, current_round, combination)
    feed = create_feed(
        history_path, current_round.test_start, current_round.test_end, combination.bar_size
    )
    bars = list(feed.bars())
    return run_combination(settings, feed.instrument, bars, warmup_bars, combination, cash)


def read_warmup_bars(
    history_path: Path, current_round: Round, combination: Combination
) -> list[Bar]:
    """Return the last bars of the training days, in the bar size of the combination."""
    feed = create_feed(
        history_path, current_round.train_start, current_round.test_start, combination.bar_size
    )
    # One bar more than the long window gives the strategy two full averages, so it already has a
    # last difference. A deque with maxlen drops the oldest bar when it is full.
    return list(deque(feed.bars(), maxlen=combination.long_window + 1))
