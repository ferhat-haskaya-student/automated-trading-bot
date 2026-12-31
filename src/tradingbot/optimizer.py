"""Search for the best strategy windows with walk-forward validation."""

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
from tradingbot.config import ConfigError, OptimizerSettings, Settings
from tradingbot.engine import Engine
from tradingbot.feeds.history import HistoryFeed
from tradingbot.feeds.memory import MemoryFeed
from tradingbot.models import Bar, Fill, Instrument, Side
from tradingbot.recorders.memory import MemoryRecorder
from tradingbot.risk import RiskManager
from tradingbot.storage import get_history_path
from tradingbot.strategies.ma_crossover import MACrossover

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WindowPair:
    """The lengths of the short and the long moving average."""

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
class PairResult:
    """The result of one pair of windows on some bars."""

    pair: WindowPair
    end_value: Decimal
    finished_trades: int


@dataclass(frozen=True)
class RoundResult:
    """The chosen pair of one round and the result of its test."""

    round: Round
    # The result of the training, or None if no pair had enough trades.
    chosen: PairResult | None
    start_value: Decimal
    end_value: Decimal
    test_trades: int


def optimize(settings: Settings, data_folder: Path) -> list[RoundResult]:
    """Train and test all rounds and return their results."""
    market = settings.market
    history_path = get_history_path(data_folder, market.source, market.symbol, market.bar_size)
    # Ranges without a valid pair should give an error before any worker process starts.
    create_pairs(settings.optimizer)
    rounds = create_rounds(
        settings.backtest.start,
        settings.backtest.end,
        settings.optimizer.train_days,
        settings.optimizer.test_days,
    )
    trainings = train_all_rounds(settings, history_path, rounds)
    return test_all_rounds(settings, history_path, rounds, trainings)


def create_pairs(optimizer: OptimizerSettings) -> list[WindowPair]:
    """Return all pairs where the short window is smaller than the long window."""
    short_from, short_to, short_step = optimizer.short_range
    long_from, long_to, long_step = optimizer.long_range
    pairs = []
    # range() stops before its end, so 1 is added to include the last value.
    for short_window in range(short_from, short_to + 1, short_step):
        for long_window in range(long_from, long_to + 1, long_step):
            if short_window < long_window:
                pairs.append(WindowPair(short_window, long_window))
    if not pairs:
        raise ConfigError(
            "optimizer.short_range and optimizer.long_range give no pair where the short window "
            "is smaller than the long window"
        )
    return pairs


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


def run_pair(
    settings: Settings,
    instrument: Instrument,
    bars: list[Bar],
    warmup_bars: list[Bar],
    pair: WindowPair,
    cash: Decimal,
) -> PairResult:
    """Trade the bars with one pair of windows and return the result."""
    strategy = MACrossover(pair.short_window, pair.long_window)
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
    return PairResult(pair, calculate_end_value(broker), count_sales(recorder.fills))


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
) -> list[list[PairResult]]:
    """Train the rounds in parallel and return the results in the order of the rounds."""
    # The rounds can be trained in parallel, because every training starts with the same initial
    # cash and reads only its own days. No training needs the result of another one.
    trainings = []
    with ProcessPoolExecutor(
        # Windows always starts new processes from zero ("spawn"). Using the same way on every
        # system avoids copying a process in which the Parquet library already has threads.
        mp_context=multiprocessing.get_context("spawn"),
        # The training tries many pairs, so messages about its single orders would fill the
        # terminal. The tests run in the main process and still log them.
        initializer=logging.disable,
        initargs=(logging.WARNING,),
    ) as executor:
        # repeat() gives the same settings and the same path to every round.
        results = executor.map(train_from_file, repeat(settings), repeat(history_path), rounds)
        for current_round, training in zip(rounds, results):
            trainings.append(training)
            logger.info("Trained round %d of %d", current_round.number, len(rounds))
    return trainings


def train_from_file(
    settings: Settings, history_path: Path, current_round: Round
) -> list[PairResult]:
    """Read the training days of one round and train on them, inside a worker process."""
    # A new process can only find functions at the top level of a module, so this is not inside
    # train_all_rounds. It gets the path and not the bars, so each process holds only the bars
    # of its own round, and no bars are copied between the processes.
    feed = HistoryFeed(history_path, current_round.train_start, current_round.test_start)
    return train_round(settings, feed.instrument, list(feed.bars()))


def train_round(settings: Settings, instrument: Instrument, bars: list[Bar]) -> list[PairResult]:
    """Run all pairs on the training bars and return their results."""
    results = []
    for pair in create_pairs(settings.optimizer):
        result = run_pair(settings, instrument, bars, [], pair, settings.backtest.initial_cash)
        results.append(result)
    return results


def choose_best(results: list[PairResult], min_trades: int) -> PairResult | None:
    """Return the result with the highest end value, or None if no pair has enough trades."""
    best = None
    for result in results:
        if result.finished_trades < min_trades:
            continue
        # With equal values, the first one stays the best.
        if best is None or result.end_value > best.end_value:
            best = result
    return best


def test_all_rounds(
    settings: Settings,
    history_path: Path,
    rounds: list[Round],
    trainings: list[list[PairResult]],
) -> list[RoundResult]:
    """Test the rounds one after the other and return their results."""
    # The tests cannot run in parallel, because each one starts with the cash that the test
    # before it had at its end.
    cash = settings.backtest.initial_cash
    round_results = []
    for current_round, training in zip(rounds, trainings):
        chosen = choose_best(training, settings.optimizer.min_trades)
        round_result = test_round(settings, history_path, current_round, chosen, cash)
        round_results.append(round_result)
        cash = round_result.end_value
    return round_results


def test_round(
    settings: Settings,
    history_path: Path,
    current_round: Round,
    chosen: PairResult | None,
    cash: Decimal,
) -> RoundResult:
    """Run the chosen pair on the test days, or keep the cash if there is no pair."""
    if chosen is None:
        return RoundResult(current_round, None, cash, cash, 0)
    result = run_test_days(settings, history_path, current_round, chosen.pair, cash)
    return RoundResult(current_round, chosen, cash, result.end_value, result.finished_trades)


def test_current_settings(
    settings: Settings, history_path: Path, rounds: list[Round]
) -> PairResult:
    """Run the windows from the strategy section on all test days in one go."""
    # The test days have no gaps, so they can be used like the test of one long round.
    long_round = replace(rounds[0], test_end=rounds[-1].test_end)
    pair = WindowPair(settings.strategy.short_window, settings.strategy.long_window)
    return run_test_days(settings, history_path, long_round, pair, settings.backtest.initial_cash)


def run_test_days(
    settings: Settings,
    history_path: Path,
    current_round: Round,
    pair: WindowPair,
    cash: Decimal,
) -> PairResult:
    """Run one pair on the test days of a round, after a warm-up on the bars before them."""
    warmup_bars = read_warmup_bars(history_path, current_round, pair.long_window)
    feed = HistoryFeed(history_path, current_round.test_start, current_round.test_end)
    return run_pair(settings, feed.instrument, list(feed.bars()), warmup_bars, pair, cash)


def read_warmup_bars(history_path: Path, current_round: Round, long_window: int) -> list[Bar]:
    """Return the last bars of the training days."""
    feed = HistoryFeed(history_path, current_round.train_start, current_round.test_start)
    # One bar more than the long window gives the strategy two full averages, so it already has a
    # last difference. A deque with maxlen drops the oldest bar when it is full.
    return list(deque(feed.bars(), maxlen=long_window + 1))
