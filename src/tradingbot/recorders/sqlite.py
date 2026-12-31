"""A recorder that saves everything in a SQLite database."""

import sqlite3
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from tradingbot.models import Fill, Instrument, OrderRecord
from tradingbot.numbers import int_to_price
from tradingbot.storage import StorageError

# Numbers are saved as text, because SQLite would turn them into floats.
CREATE_TABLES = [
    """
    CREATE TABLE IF NOT EXISTS runs (
        run_id INTEGER PRIMARY KEY,
        mode TEXT NOT NULL,
        strategy TEXT NOT NULL,
        symbol TEXT NOT NULL,
        bar_size TEXT NOT NULL,
        settings TEXT NOT NULL,
        data_hash TEXT NOT NULL,
        git_commit TEXT NOT NULL,
        started_at TEXT NOT NULL,
        ended_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS orders (
        run_id INTEGER NOT NULL,
        order_id TEXT NOT NULL,
        time TEXT NOT NULL,
        side TEXT NOT NULL,
        purpose TEXT NOT NULL,
        amount TEXT NOT NULL,
        status TEXT NOT NULL,
        reason TEXT NOT NULL,
        PRIMARY KEY (run_id, order_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS fills (
        run_id INTEGER NOT NULL,
        order_id TEXT NOT NULL,
        time TEXT NOT NULL,
        side TEXT NOT NULL,
        purpose TEXT NOT NULL,
        price TEXT NOT NULL,
        amount TEXT NOT NULL,
        fee TEXT NOT NULL,
        fee_asset TEXT NOT NULL,
        PRIMARY KEY (run_id, order_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS equity (
        run_id INTEGER NOT NULL,
        time TEXT NOT NULL,
        equity TEXT NOT NULL,
        PRIMARY KEY (run_id, time)
    )
    """,
]


def time_to_text(time: datetime) -> str:
    """Return the time as ISO text in UTC."""
    return time.astimezone(UTC).isoformat(timespec="seconds")


def number_to_text(number: Decimal) -> str:
    """Return the exact number as text."""
    # The f avoids texts such as 1E-9.
    return f"{number:f}"


def get_hour(time: datetime) -> datetime:
    """Return the start of the hour."""
    return time.replace(minute=0, second=0, microsecond=0)


class SqliteRecorder:
    """Save the orders, the trades, and the equity of each run."""

    def __init__(self, path: Path, instrument: Instrument) -> None:
        """Open the database and create the missing tables."""
        self.path = path
        self.instrument = instrument
        self.run_id: int | None = None
        # The newest equity value waits here until its hour or the run is over.
        self.last_equity: tuple[datetime, Decimal] | None = None
        self.connection = self.connect()
        try:
            self.prepare_database()
        except StorageError:
            self.close()
            raise

    def connect(self) -> sqlite3.Connection:
        """Create the folder if it is missing and open the database file."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            return sqlite3.connect(self.path)
        except (OSError, sqlite3.Error) as error:
            raise self.create_error(error) from error

    def prepare_database(self) -> None:
        """Turn on WAL mode and create the missing tables."""
        # In WAL mode, new data first goes to a second file. So other programs can still read
        # the finished runs while a new run is being written.
        self.execute("PRAGMA journal_mode=WAL")
        for command in CREATE_TABLES:
            self.execute(command)

    def start_run(
        self,
        mode: str,
        strategy: str,
        bar_size: str,
        settings: str,
        data_hash: str,
        git_commit: str,
    ) -> int:
        """Add a new run and return its ID."""
        # This insert begins a transaction, and only end_run() commits it. If the program stops
        # before that, SQLite throws away everything of the run.
        cursor = self.insert(
            "runs",
            [
                # Without a value, SQLite chooses the next free ID.
                None,
                mode,
                strategy,
                self.instrument.symbol,
                bar_size,
                settings,
                data_hash,
                git_commit,
                time_to_text(datetime.now(UTC)),
                # The end time is not known yet.
                None,
            ],
        )
        self.run_id = cursor.lastrowid
        self.last_equity = None
        return self.run_id

    def record_order(self, order: OrderRecord) -> None:
        """Add an order that was sent or blocked."""
        self.insert(
            "orders",
            [
                self.run_id,
                order.order_id,
                time_to_text(order.time),
                order.side.value,
                order.purpose.value,
                number_to_text(order.amount),
                order.status.value,
                order.reason,
            ],
        )

    def record_fill(self, fill: Fill) -> None:
        """Add a finished trade with its real price."""
        price = int_to_price(fill.price, self.instrument.price_step)
        self.insert(
            "fills",
            [
                self.run_id,
                fill.order_id,
                time_to_text(fill.time),
                fill.side.value,
                fill.purpose.value,
                number_to_text(price),
                number_to_text(fill.amount),
                number_to_text(fill.fee),
                fill.fee_asset,
            ],
        )

    def record_equity(self, time: datetime, equity: Decimal) -> None:
        """Remember the equity and add the last value of each finished hour."""
        # With one-minute bars, a value for every bar would make the file about seven times larger.
        if self.last_equity is not None:
            last_time = self.last_equity[0]
            if get_hour(time) != get_hour(last_time):
                self.save_last_equity()
        self.last_equity = (time, equity)

    def save_last_equity(self) -> None:
        """Add the newest equity value, if there is one."""
        if self.last_equity is None:
            return
        time, equity = self.last_equity
        self.insert("equity", [self.run_id, time_to_text(time), number_to_text(equity)])
        self.last_equity = None

    def end_run(self) -> None:
        """Set the end time and save everything of the run at once."""
        self.save_last_equity()
        end_time = time_to_text(datetime.now(UTC))
        self.execute("UPDATE runs SET ended_at = ? WHERE run_id = ?", [end_time, self.run_id])
        try:
            self.connection.commit()
        except sqlite3.Error as error:
            raise self.create_error(error) from error

    def close(self) -> None:
        """Close the database. A run without an end is not saved."""
        try:
            self.connection.close()
        except sqlite3.Error as error:
            raise self.create_error(error) from error

    def insert(self, table: str, values: list) -> sqlite3.Cursor:
        """Add one row, with the values in the order of the columns."""
        placeholders = ", ".join(["?"] * len(values))
        return self.execute(f"INSERT INTO {table} VALUES ({placeholders})", values)

    def execute(self, command: str, values: list | tuple = ()) -> sqlite3.Cursor:
        """Run one SQL command and turn a database error into a StorageError."""
        try:
            return self.connection.execute(command, values)
        except sqlite3.Error as error:
            raise self.create_error(error) from error

    def create_error(self, error: Exception) -> StorageError:
        """Create the error for a database that cannot be used."""
        return StorageError(f"Could not use the database {self.path}: {error}")
