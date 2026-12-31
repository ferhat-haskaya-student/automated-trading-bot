"""Create the report of the strategy optimizer."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from tradingbot.config import Settings
from tradingbot.optimizer import PairResult, RoundResult, WindowPair, create_pairs
from tradingbot.report import (
    UsedPrices,
    calculate_change_pct,
    convert_to_texts,
    format_number,
    get_currency,
    save_files,
)


@dataclass(frozen=True)
class RoundReport:
    """One line in the table of rounds."""

    number: int
    first_test_day: date
    # Unlike the end of a round, this day is part of the test.
    last_test_day: date
    # The windows and the training result are None if no pair was chosen.
    short_window: int | None
    long_window: int | None
    training_result_pct: Decimal | None
    test_result_pct: Decimal
    start_value: Decimal
    end_value: Decimal
    test_trades: int


@dataclass(frozen=True)
class OptimizerReport:
    """The result of all rounds, compared with the current settings and the coin."""

    coin: str
    strategy: str
    bar_size: str
    train_days: int
    test_days: int
    pair_count: int
    rounds: list[RoundReport]
    first_test_day: date
    last_test_day: date
    start_value: Decimal
    end_value: Decimal
    profit: Decimal
    profit_pct: Decimal
    test_trades: int
    rounds_with_gain: int
    average_test_pct: float
    test_pct_deviation: float
    current_pair: WindowPair
    current_end_value: Decimal
    current_trades: int
    coin_change_pct: Decimal
    recommended_pair: WindowPair | None


def create_optimizer_report(
    settings: Settings,
    round_results: list[RoundResult],
    current_result: PairResult,
    prices: UsedPrices,
) -> OptimizerReport:
    """Calculate all numbers of the report."""
    initial_cash = settings.backtest.initial_cash
    rounds = [create_round_report(result, initial_cash) for result in round_results]
    end_value = rounds[-1].end_value
    average, deviation = calculate_statistics(rounds)
    return OptimizerReport(
        coin=settings.market.symbol,
        strategy=settings.strategy.name,
        bar_size=settings.market.bar_size,
        train_days=settings.optimizer.train_days,
        test_days=settings.optimizer.test_days,
        pair_count=len(create_pairs(settings.optimizer)),
        rounds=rounds,
        first_test_day=rounds[0].first_test_day,
        last_test_day=rounds[-1].last_test_day,
        start_value=initial_cash,
        end_value=end_value,
        profit=end_value - initial_cash,
        profit_pct=calculate_change_pct(initial_cash, end_value),
        test_trades=sum(line.test_trades for line in rounds),
        rounds_with_gain=count_gains(rounds),
        average_test_pct=average,
        test_pct_deviation=deviation,
        current_pair=current_result.pair,
        current_end_value=current_result.end_value,
        current_trades=current_result.finished_trades,
        coin_change_pct=calculate_change_pct(prices.first_open, prices.last_close),
        recommended_pair=find_recommended_pair(round_results),
    )


def create_round_report(result: RoundResult, initial_cash: Decimal) -> RoundReport:
    """Describe one round for the table."""
    short_window = None
    long_window = None
    training_result_pct = None
    if result.chosen is not None:
        short_window = result.chosen.pair.short_window
        long_window = result.chosen.pair.long_window
        # Every training starts with the initial cash, not with the cash of the last test.
        training_result_pct = calculate_change_pct(initial_cash, result.chosen.end_value)
    return RoundReport(
        number=result.round.number,
        first_test_day=result.round.test_start,
        last_test_day=result.round.test_end - timedelta(days=1),
        short_window=short_window,
        long_window=long_window,
        training_result_pct=training_result_pct,
        test_result_pct=calculate_change_pct(result.start_value, result.end_value),
        start_value=result.start_value,
        end_value=result.end_value,
        test_trades=result.test_trades,
    )


def calculate_statistics(rounds: list[RoundReport]) -> tuple[float, float]:
    """Return the average and the standard deviation of the test results in percent."""
    # These two numbers are only statistics for reading, and no trade or money value depends on
    # them, so floats are fine here. All money stays Decimal.
    results = [float(line.test_result_pct) for line in rounds]
    return float(np.mean(results)), float(np.std(results))


def count_gains(rounds: list[RoundReport]) -> int:
    """Count the rounds that ended with more money than they started with."""
    count = 0
    for line in rounds:
        if line.end_value > line.start_value:
            count += 1
    return count


def find_recommended_pair(round_results: list[RoundResult]) -> WindowPair | None:
    """Return the chosen pair of the last round, or None if it has none."""
    # The last round was trained on the newest prices.
    chosen = round_results[-1].chosen
    if chosen is None:
        return None
    return chosen.pair


def format_optimizer_report(report: OptimizerReport) -> str:
    """Return the report as text for the terminal."""
    lines = [
        "Optimizer finished",
        f"Coin:                {report.coin}",
        f"Strategy:            {report.strategy}",
        f"Bar size:            {report.bar_size}",
        f"Training days:       {report.train_days} per round",
        f"Test days:           {report.test_days} per round",
        f"Window pairs:        {report.pair_count}",
        "",
    ]
    lines += format_rounds(report.rounds)
    lines.append("")
    lines += format_summary(report)
    lines.append("")
    lines += format_comparison(report)
    lines.append("")
    lines += format_recommendation(report.recommended_pair)
    lines.append("All results are after fees. Past results are no promise for the future.")
    return "\n".join(lines)


def format_rounds(rounds: list[RoundReport]) -> list[str]:
    """Return the table with one line for each round."""
    lines = ["Round  First test day  Last test day  Windows     Training      Test  Trades"]
    for line in rounds:
        windows = "none"
        training = "none"
        if line.training_result_pct is not None:
            windows = f"{line.short_window} and {line.long_window}"
            training = f"{format_number(line.training_result_pct)}%"
        test = f"{format_number(line.test_result_pct)}%"
        # The number after < or > is the width of the column.
        lines.append(
            f"{line.number:>5}  {line.first_test_day!s:<14}  {line.last_test_day!s:<13}  "
            f"{windows:<10}  {training:>8}  {test:>8}  {line.test_trades:>6}"
        )
    return lines


def format_summary(report: OptimizerReport) -> list[str]:
    """Return the lines about all tests together."""
    currency = get_currency(report.coin)
    return [
        f"Tested days:         {report.first_test_day} to {report.last_test_day}",
        f"Start value:         {format_number(report.start_value)} {currency}",
        f"End value:           {format_number(report.end_value)} {currency}",
        f"Profit or loss:      {format_number(report.profit)} {currency} "
        f"({format_number(report.profit_pct)}%)",
        f"Test trades:         {report.test_trades}",
        f"Rounds with a gain:  {report.rounds_with_gain} of {len(report.rounds)}",
        f"Average test result: {format_number(report.average_test_pct)}%",
        f"Standard deviation:  {format_number(report.test_pct_deviation)}%",
    ]


def format_comparison(report: OptimizerReport) -> list[str]:
    """Return the lines about the current settings and the coin on the same days."""
    current_pct = calculate_change_pct(report.start_value, report.current_end_value)
    return [
        "For comparison, on the same days",
        f"Current windows:     {format_pair(report.current_pair)}",
        f"Current end value:   {format_number(report.current_end_value)} "
        f"{get_currency(report.coin)} ({format_number(current_pct)}%)",
        f"Current trades:      {report.current_trades}",
        f"Coin price change:   {format_number(report.coin_change_pct)}%",
    ]


def format_recommendation(pair: WindowPair | None) -> list[str]:
    """Return the lines about the recommended windows."""
    if pair is None:
        return [
            "Recommended windows: none",
            "No pair had enough trades in the training of the last round.",
        ]
    return [
        f"Recommended windows: {format_pair(pair)}",
        "You can write these windows into settings.toml, as short_window and long_window.",
    ]


def format_pair(pair: WindowPair) -> str:
    """Return a pair as text, such as 10 and 30."""
    return f"{pair.short_window} and {pair.long_window}"


def save_optimizer_report(
    report: OptimizerReport, report_folder: Path, run_time: datetime
) -> tuple[Path, Path]:
    """Save the report as JSON and the rounds as CSV, and return both paths."""
    # A colon is not allowed in file names on Windows, so the time is written with dashes.
    name = f"optimizer_{run_time:%Y-%m-%d_%H-%M-%S}"
    report_path = report_folder / f"{name}.json"
    rounds_path = report_folder / f"{name}_rounds.csv"
    round_rows = [convert_to_texts(line) for line in report.rounds]
    values = convert_to_texts(report)
    values["rounds"] = round_rows
    # Without dtype=object, one missing window would turn all windows into floats such as 30.0.
    round_table = pd.DataFrame(round_rows, dtype=object)
    save_files(values, report_path, round_table, rounds_path)
    return report_path, rounds_path
