"""Create the report of a backtest from the saved run and its prices."""

import json
import sqlite3
from dataclasses import asdict, dataclass, fields
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path

import pandas as pd

from tradingbot.config import SAVED_BAR_SIZE
from tradingbot.models import OrderStatus, Purpose, Side
from tradingbot.numbers import int_to_price
from tradingbot.storage import (
    READ_ERRORS,
    StorageError,
    create_read_error,
    get_history_path,
    read_instrument,
)

# These columns hold numbers that are saved as text.
NUMBER_COLUMNS = {
    "runs": [],
    "orders": ["amount"],
    "fills": ["price", "amount", "fee"],
    "equity": ["equity"],
}


@dataclass(frozen=True)
class UsedPrices:
    """The first and the last price of a backtest."""

    first_time: datetime
    last_time: datetime
    first_open: Decimal
    last_close: Decimal


@dataclass(frozen=True)
class RunData:
    """Everything that was saved about one run."""

    run_id: int
    settings: dict
    orders: pd.DataFrame
    fills: pd.DataFrame
    equity: pd.DataFrame
    prices: UsedPrices


@dataclass(frozen=True)
class Trade:
    """One buy with the sale that follows it."""

    buy_order_id: str
    buy_time: str
    buy_price: Decimal
    bought_amount: Decimal
    buy_fee: Decimal
    buy_fee_asset: str
    sale_order_id: str
    sale_time: str
    sale_purpose: str
    sale_price: Decimal
    sold_amount: Decimal
    sale_fee: Decimal
    sale_fee_asset: str
    result: Decimal


@dataclass(frozen=True)
class BacktestReport:
    """The result of one backtest."""

    run_id: int
    coin: str
    strategy: str
    short_window: int
    long_window: int
    bar_size: str
    first_bar_time: datetime
    last_bar_time: datetime
    start_value: Decimal
    end_value: Decimal
    profit: Decimal
    profit_pct: Decimal
    coin_change_pct: Decimal
    finished_trades: int
    profitable_trades: int
    stop_loss_sales: int
    blocked_buys: int
    largest_loss: Decimal
    largest_drop_pct: Decimal
    fees: Decimal
    has_open_position: bool


def read_run_data(database_path: Path, data_folder: Path, run_id: int) -> RunData:
    """Read one run from the database and its prices from the price file."""
    tables = read_tables(database_path, run_id)
    if tables["runs"].empty:
        raise StorageError(f"There is no run {run_id} in {database_path}")
    settings = json.loads(tables["runs"]["settings"].iloc[0])
    market = settings["market"]
    start = date.fromisoformat(settings["backtest"]["start"])
    end = date.fromisoformat(settings["backtest"]["end"])
    path = get_history_path(data_folder, market["source"], market["symbol"], SAVED_BAR_SIZE)
    return RunData(
        run_id=run_id,
        settings=settings,
        orders=tables["orders"],
        fills=tables["fills"],
        equity=tables["equity"],
        prices=read_used_prices(path, start, end),
    )


def read_tables(database_path: Path, run_id: int) -> dict[str, pd.DataFrame]:
    """Read the rows of one run from all tables."""
    # SQLite would create an empty database if the file is missing.
    if not database_path.is_file():
        raise StorageError(f"Database not found: {database_path}")
    connection = sqlite3.connect(database_path)
    try:
        tables = {}
        for name in NUMBER_COLUMNS:
            tables[name] = read_table(connection, name, run_id)
        return tables
    except pd.errors.DatabaseError as error:
        raise StorageError(f"Could not read the database {database_path}: {error}") from error
    finally:
        connection.close()


def read_table(connection: sqlite3.Connection, name: str, run_id: int) -> pd.DataFrame:
    """Read the rows of one run from one table, with exact numbers."""
    # The rowid keeps the order in which the rows were saved. The time is not enough, because
    # a buy and its stop-loss sale can happen on the same bar.
    query = f"SELECT * FROM {name} WHERE run_id = ? ORDER BY rowid"
    table = pd.read_sql_query(query, connection, params=(run_id,))
    for column in NUMBER_COLUMNS[name]:
        table[column] = [Decimal(text) for text in table[column]]
    return table


def read_used_prices(path: Path, start: date, end: date) -> UsedPrices:
    """Read the first open and the last close price between two dates. The end is not included."""
    price_step = read_instrument(path).price_step
    used_dates = [
        ("time", ">=", get_midnight(start)),
        ("time", "<", get_midnight(end)),
    ]
    try:
        bars = pd.read_parquet(path, columns=["time", "open", "close"], filters=used_dates)
    except READ_ERRORS as error:
        raise create_read_error(path) from error
    return UsedPrices(
        first_time=bars["time"].iloc[0].to_pydatetime(),
        last_time=bars["time"].iloc[-1].to_pydatetime(),
        first_open=int_to_price(int(bars["open"].iloc[0]), price_step),
        last_close=int_to_price(int(bars["close"].iloc[-1]), price_step),
    )


def get_midnight(day: date) -> datetime:
    """Return the start of a day in UTC."""
    return datetime.combine(day, time.min, tzinfo=UTC)


def find_trades(fills: pd.DataFrame) -> list[Trade]:
    """Connect every sale with the buy before it."""
    trades = []
    buy = None
    for fill in fills.itertuples(index=False):
        if fill.side == Side.BUY.value:
            buy = fill
        else:
            trades.append(create_trade(buy, fill))
    return trades


def create_trade(buy: tuple, sale: tuple) -> Trade:
    """Describe a finished trade and calculate its result."""
    # The fee of the buy is not subtracted here. It was taken in the coin, so the sold amount
    # is already smaller than the bought amount.
    result = sale.price * sale.amount - sale.fee - buy.price * buy.amount
    return Trade(
        buy_order_id=buy.order_id,
        buy_time=buy.time,
        buy_price=buy.price,
        bought_amount=buy.amount,
        buy_fee=buy.fee,
        buy_fee_asset=buy.fee_asset,
        sale_order_id=sale.order_id,
        sale_time=sale.time,
        sale_purpose=sale.purpose,
        sale_price=sale.price,
        sold_amount=sale.amount,
        sale_fee=sale.fee,
        sale_fee_asset=sale.fee_asset,
        result=result,
    )


def create_report(run_data: RunData, trades: list[Trade]) -> BacktestReport:
    """Calculate all numbers of the report."""
    settings = run_data.settings
    prices = run_data.prices
    coin = settings["market"]["symbol"]
    start_value = Decimal(settings["backtest"]["initial_cash"])
    end_value = run_data.equity["equity"].iloc[-1]
    return BacktestReport(
        run_id=run_data.run_id,
        coin=coin,
        strategy=settings["strategy"]["name"],
        short_window=settings["strategy"]["short_window"],
        long_window=settings["strategy"]["long_window"],
        bar_size=settings["market"]["bar_size"],
        first_bar_time=prices.first_time,
        last_bar_time=prices.last_time,
        start_value=start_value,
        end_value=end_value,
        profit=end_value - start_value,
        profit_pct=calculate_change_pct(start_value, end_value),
        coin_change_pct=calculate_change_pct(prices.first_open, prices.last_close),
        finished_trades=len(trades),
        profitable_trades=count_profitable_trades(trades),
        stop_loss_sales=count_rows(run_data.fills, "purpose", Purpose.STOP.value),
        blocked_buys=count_rows(run_data.orders, "status", OrderStatus.BLOCKED.value),
        largest_loss=find_largest_loss(trades),
        largest_drop_pct=find_largest_drop(start_value, run_data.equity),
        fees=calculate_fees(run_data.fills, get_currency(coin)),
        has_open_position=is_position_open(run_data.fills),
    )


def get_currency(coin: str) -> str:
    """Return the currency of a coin such as BTC/USD."""
    return coin.split("/")[1]


def calculate_change_pct(old_value: Decimal, new_value: Decimal) -> Decimal:
    """Return the change between two values in percent."""
    return (new_value - old_value) / old_value * 100


def count_rows(table: pd.DataFrame, column: str, value: str) -> int:
    """Count the rows that have the value in the column."""
    return int((table[column] == value).sum())


def count_profitable_trades(trades: list[Trade]) -> int:
    """Count the trades that earned money."""
    count = 0
    for trade in trades:
        if trade.result > 0:
            count += 1
    return count


def find_largest_loss(trades: list[Trade]) -> Decimal:
    """Return the most money lost on one trade, or 0 if no trade lost money."""
    largest_loss = Decimal(0)
    for trade in trades:
        largest_loss = max(largest_loss, -trade.result)
    return largest_loss


def find_largest_drop(start_value: Decimal, equity: pd.DataFrame) -> Decimal:
    """Return the largest fall of the account below its highest value so far, in percent."""
    # The database has one value per hour, so a short drop within an hour can be missed.
    highest_value = start_value
    largest_drop = Decimal(0)
    for value in equity["equity"]:
        highest_value = max(highest_value, value)
        drop = -calculate_change_pct(highest_value, value)
        largest_drop = max(largest_drop, drop)
    return largest_drop


def calculate_fees(fills: pd.DataFrame, currency: str) -> Decimal:
    """Return the sum of all fees in the currency."""
    total = Decimal(0)
    for fill in fills.itertuples(index=False):
        if fill.fee_asset == currency:
            total += fill.fee
        else:
            # A fee in the coin is worth the price of the coin at that moment.
            total += fill.fee * fill.price
    return total


def is_position_open(fills: pd.DataFrame) -> bool:
    """Tell whether the last buy was not sold."""
    if fills.empty:
        return False
    return fills["side"].iloc[-1] == Side.BUY.value


def format_report(report: BacktestReport) -> str:
    """Return the report as text for the terminal."""
    currency = get_currency(report.coin)
    open_position = "yes" if report.has_open_position else "no"
    lines = [
        "Backtest finished",
        f"Run:                {report.run_id}",
        f"Coin:               {report.coin}",
        f"Strategy:           {report.strategy} "
        f"(windows {report.short_window} and {report.long_window})",
        f"Bar size:           {report.bar_size}",
        f"First bar:          {report.first_bar_time:%Y-%m-%d %H:%M} UTC",
        f"Last bar:           {report.last_bar_time:%Y-%m-%d %H:%M} UTC",
        f"Start value:        {format_number(report.start_value)} {currency}",
        f"End value:          {format_number(report.end_value)} {currency}",
        f"Profit or loss:     {format_number(report.profit)} {currency} "
        f"({format_number(report.profit_pct)}%)",
        f"Coin price change:  {format_number(report.coin_change_pct)}%",
        f"Finished trades:    {report.finished_trades}",
        f"Trades with profit: {report.profitable_trades}",
        f"Stop-loss sales:    {report.stop_loss_sales}",
        f"Blocked buys:       {report.blocked_buys}",
        f"Largest trade loss: {format_number(report.largest_loss)} {currency}",
        f"Largest drop:       {format_number(report.largest_drop_pct)}%",
        f"Fees:               {format_number(report.fees)} {currency}",
        f"Open position:      {open_position}",
    ]
    return "\n".join(lines)


def format_number(number: Decimal | float) -> str:
    """Return a number with two decimals and thousands separators."""
    return f"{number:,.2f}"


def save_report(
    report: BacktestReport, trades: list[Trade], report_folder: Path
) -> tuple[Path, Path]:
    """Save the report as JSON and the trades as CSV, and return both paths."""
    report_path = report_folder / f"run_{report.run_id}.json"
    trades_path = report_folder / f"run_{report.run_id}_trades.csv"
    # Without any trade there are no rows, so the column names have to be given.
    column_names = [field.name for field in fields(Trade)]
    trade_table = pd.DataFrame([convert_to_texts(trade) for trade in trades], columns=column_names)
    save_files(convert_to_texts(report), report_path, trade_table, trades_path)
    return report_path, trades_path


def save_files(values: dict, report_path: Path, table: pd.DataFrame, table_path: Path) -> None:
    """Save the values of a report as JSON and its table as CSV, in the same folder."""
    report_folder = report_path.parent
    report_text = json.dumps(values, indent=2)
    try:
        report_folder.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report_text + "\n", encoding="utf-8")
        table.to_csv(table_path, index=False)
    except OSError as error:
        raise StorageError(f"Could not save the report in {report_folder}: {error}") from error


def convert_to_texts(record: object) -> dict:
    """Return the fields of a dataclass record, with exact numbers, dates, and times as text."""
    values = asdict(record)
    for name, value in values.items():
        if isinstance(value, Decimal):
            # The f avoids texts such as 1E-9.
            values[name] = f"{value:f}"
        # A datetime is also a date.
        if isinstance(value, date):
            values[name] = value.isoformat()
    return values
