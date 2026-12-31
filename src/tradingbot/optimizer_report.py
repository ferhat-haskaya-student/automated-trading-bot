"""Create the report of the strategy optimizer."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from tradingbot.config import Settings
from tradingbot.optimizer import Combination, CombinationResult, RoundResult, create_combinations
from tradingbot.report import (
    UsedPrices,
    calculate_change_pct,
    convert_to_texts,
    format_number,
    get_currency,
    save_files,
)

# The reasons for a round without trading, as they are shown in the table.
NO_PROFIT = "no profit"
TOO_FEW_TRADES = "too few trades"
REASON_TEXTS = {
    NO_PROFIT: "Even the best combination made no profit on the training days",
    TOO_FEW_TRADES: "No combination had enough trades on the training days",
}


@dataclass(frozen=True)
class RoundReport:
    """One line in the table of rounds."""

    number: int
    first_test_day: date
    # Unlike the end of a round, this day is part of the test.
    last_test_day: date
    # These four values are None if no combination had enough trades in the training.
    bar_size: str | None
    short_window: int | None
    long_window: int | None
    training_result_pct: Decimal | None
    traded: bool
    # This is None if the bot traded.
    no_trade_reason: str | None
    test_result_pct: Decimal
    start_value: Decimal
    end_value: Decimal
    test_trades: int


@dataclass(frozen=True)
class OptimizerReport:
    """The result of all rounds, compared with the current settings and the coin."""

    coin: str
    strategy: str
    train_days: int
    test_days: int
    bar_sizes: tuple[str, ...]
    combination_count: int
    can_stay_out: bool
    rounds: list[RoundReport]
    first_test_day: date
    last_test_day: date
    start_value: Decimal
    end_value: Decimal
    profit: Decimal
    profit_pct: Decimal
    test_trades: int
    rounds_with_gain: int
    rounds_without_trading: int
    traded_rounds_by_bar_size: dict[str, int]
    average_test_pct: float
    test_pct_deviation: float
    current_combination: Combination
    current_end_value: Decimal
    current_trades: int
    coin_change_pct: Decimal
    # The combination is None if the bot recommends not to trade, and then there is a reason.
    recommended_combination: Combination | None
    no_trade_reason: str | None


def create_optimizer_report(
    settings: Settings,
    round_results: list[RoundResult],
    current_result: CombinationResult,
    prices: UsedPrices,
) -> OptimizerReport:
    """Calculate all numbers of the report."""
    initial_cash = settings.backtest.initial_cash
    rounds = [create_round_report(result, initial_cash) for result in round_results]
    end_value = rounds[-1].end_value
    optimizer = settings.optimizer
    average, deviation = calculate_statistics(rounds)
    return OptimizerReport(
        coin=settings.market.symbol,
        strategy=settings.strategy.name,
        train_days=optimizer.train_days,
        test_days=optimizer.test_days,
        bar_sizes=optimizer.bar_sizes,
        combination_count=len(create_combinations(optimizer)),
        can_stay_out=optimizer.can_stay_out,
        rounds=rounds,
        first_test_day=rounds[0].first_test_day,
        last_test_day=rounds[-1].last_test_day,
        start_value=initial_cash,
        end_value=end_value,
        profit=end_value - initial_cash,
        profit_pct=calculate_change_pct(initial_cash, end_value),
        test_trades=sum(line.test_trades for line in rounds),
        rounds_with_gain=count_gains(rounds),
        rounds_without_trading=count_rounds_without_trading(rounds),
        traded_rounds_by_bar_size=count_traded_rounds(rounds, optimizer.bar_sizes),
        average_test_pct=average,
        test_pct_deviation=deviation,
        current_combination=current_result.combination,
        current_end_value=current_result.end_value,
        current_trades=current_result.finished_trades,
        coin_change_pct=calculate_change_pct(prices.first_open, prices.last_close),
        recommended_combination=find_recommendation(round_results[-1]),
        no_trade_reason=find_no_trade_reason(round_results[-1]),
    )


def create_round_report(result: RoundResult, initial_cash: Decimal) -> RoundReport:
    """Describe one round for the table."""
    bar_size = None
    short_window = None
    long_window = None
    training_result_pct = None
    if result.best is not None:
        bar_size = result.best.combination.bar_size
        short_window = result.best.combination.short_window
        long_window = result.best.combination.long_window
        # Every training starts with the initial cash, not with the cash of the last test.
        training_result_pct = calculate_change_pct(initial_cash, result.best.end_value)
    return RoundReport(
        number=result.round.number,
        first_test_day=result.round.test_start,
        last_test_day=result.round.test_end - timedelta(days=1),
        bar_size=bar_size,
        short_window=short_window,
        long_window=long_window,
        training_result_pct=training_result_pct,
        traded=result.traded,
        no_trade_reason=find_no_trade_reason(result),
        test_result_pct=calculate_change_pct(result.start_value, result.end_value),
        start_value=result.start_value,
        end_value=result.end_value,
        test_trades=result.test_trades,
    )


def find_no_trade_reason(result: RoundResult) -> str | None:
    """Return why the bot did not trade in the test, or None if it traded."""
    if result.traded:
        return None
    if result.best is None:
        return TOO_FEW_TRADES
    return NO_PROFIT


def calculate_statistics(rounds: list[RoundReport]) -> tuple[float, float]:
    """Return the average and the standard deviation of the test results in percent."""
    # These two numbers are only statistics for reading, and no trade or money value depends on
    # them, so floats are fine here. All money stays Decimal.
    # A round without trading counts as 0%, because the money stayed the same.
    results = [float(line.test_result_pct) for line in rounds]
    return float(np.mean(results)), float(np.std(results))


def count_gains(rounds: list[RoundReport]) -> int:
    """Count the rounds that ended with more money than they started with."""
    count = 0
    for line in rounds:
        if line.end_value > line.start_value:
            count += 1
    return count


def count_rounds_without_trading(rounds: list[RoundReport]) -> int:
    """Count the rounds in which the bot stayed out."""
    count = 0
    for line in rounds:
        if not line.traded:
            count += 1
    return count


def count_traded_rounds(rounds: list[RoundReport], bar_sizes: tuple[str, ...]) -> dict[str, int]:
    """Count for every bar size in how many rounds it was traded."""
    counts = {}
    for bar_size in bar_sizes:
        counts[bar_size] = 0
    for line in rounds:
        if line.traded:
            counts[line.bar_size] += 1
    return counts


def find_recommendation(last_result: RoundResult) -> Combination | None:
    """Return the combination that was traded in the last round, or None if the bot stayed out."""
    # The last round was trained on the newest prices, so its decision is the recommendation.
    if not last_result.traded:
        return None
    return last_result.best.combination


def format_optimizer_report(report: OptimizerReport) -> str:
    """Return the report as text for the terminal."""
    staying_out = "allowed" if report.can_stay_out else "not allowed"
    lines = [
        "Optimizer finished",
        f"Coin:                {report.coin}",
        f"Strategy:            {report.strategy}",
        f"Training days:       {report.train_days} per round",
        f"Test days:           {report.test_days} per round",
        f"Bar sizes:           {', '.join(report.bar_sizes)}",
        f"Combinations:        {report.combination_count}",
        f"Staying out:         {staying_out}",
        "",
    ]
    lines += format_rounds(report.rounds)
    lines.append("")
    lines += format_summary(report)
    lines.append("")
    lines += format_comparison(report)
    lines.append("")
    lines += format_recommendation(report)
    lines.append("All results are after fees. Past results are no promise for the future.")
    return "\n".join(lines)


def format_rounds(rounds: list[RoundReport]) -> list[str]:
    """Return the table with one line for each round."""
    lines = [
        "Round  Test from   Test to     Bar size  Windows     Training      Test  Trades  Reason"
    ]
    reasons = []
    for line in rounds:
        lines.append(format_round(line))
        if line.no_trade_reason is not None and line.no_trade_reason not in reasons:
            reasons.append(line.no_trade_reason)
    # The short reasons in the table are explained once below it.
    for reason in reasons:
        lines.append(f'"{reason}" means: {REASON_TEXTS[reason]}.')
    return lines


def format_round(line: RoundReport) -> str:
    """Return one line of the table."""
    bar_size = "none"
    windows = "none"
    training = "none"
    if line.training_result_pct is not None:
        bar_size = line.bar_size
        windows = f"{line.short_window} and {line.long_window}"
        training = f"{format_number(line.training_result_pct)}%"
    test = "no trade"
    reason = line.no_trade_reason
    if line.traded:
        test = f"{format_number(line.test_result_pct)}%"
        reason = ""
    # The number after < or > is the width of the column.
    text = (
        f"{line.number:>5}  {line.first_test_day!s:<10}  {line.last_test_day!s:<10}  "
        f"{bar_size:<8}  {windows:<10}  {training:>8}  {test:>8}  {line.test_trades:>6}  {reason}"
    )
    # Without a reason, there would be spaces at the end of the line.
    return text.rstrip()


def format_summary(report: OptimizerReport) -> list[str]:
    """Return the lines about all tests together."""
    currency = get_currency(report.coin)
    round_count = len(report.rounds)
    size_counts = []
    for bar_size, count in report.traded_rounds_by_bar_size.items():
        size_counts.append(f"{bar_size} {count}")
    return [
        f"Tested days:         {report.first_test_day} to {report.last_test_day}",
        f"Start value:         {format_number(report.start_value)} {currency}",
        f"End value:           {format_number(report.end_value)} {currency}",
        f"Profit or loss:      {format_number(report.profit)} {currency} "
        f"({format_number(report.profit_pct)}%)",
        f"Test trades:         {report.test_trades}",
        f"Rounds with a gain:  {report.rounds_with_gain} of {round_count}",
        f"Rounds not traded:   {report.rounds_without_trading} of {round_count}",
        f"Traded bar sizes:    {', '.join(size_counts)}",
        f"Average test result: {format_number(report.average_test_pct)}%",
        f"Standard deviation:  {format_number(report.test_pct_deviation)}%",
    ]


def format_comparison(report: OptimizerReport) -> list[str]:
    """Return the lines about the current settings and the coin on the same days."""
    current = report.current_combination
    current_pct = calculate_change_pct(report.start_value, report.current_end_value)
    return [
        "For comparison, on the same days",
        f"Current bar size:    {current.bar_size}",
        f"Current windows:     {current.short_window} and {current.long_window}",
        f"Current end value:   {format_number(report.current_end_value)} "
        f"{get_currency(report.coin)} ({format_number(current_pct)}%)",
        f"Current trades:      {report.current_trades}",
        f"Coin price change:   {format_number(report.coin_change_pct)}%",
    ]


def format_recommendation(report: OptimizerReport) -> list[str]:
    """Return the settings to change, or the advice not to trade with its reason."""
    combination = report.recommended_combination
    if combination is None:
        return [
            "Recommendation:      do not trade now",
            f"{REASON_TEXTS[report.no_trade_reason]} of the last round.",
        ]
    return [
        "Recommendation:      write these values into settings.toml",
        f'  bar_size = "{combination.bar_size}"',
        f"  short_window = {combination.short_window}",
        f"  long_window = {combination.long_window}",
    ]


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
