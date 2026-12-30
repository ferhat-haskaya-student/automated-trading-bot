"""Save price bars to Parquet files and read them back."""

import os
from collections.abc import Iterable, Iterator
from datetime import UTC
from decimal import Decimal, InvalidOperation
from itertools import batched
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from tradingbot.models import Bar, Instrument

BLOCK_SIZE = 10000

# Parquet has no time type for seconds, so the file holds the same times in milliseconds.
COLUMNS = [
    ("time", pa.timestamp("s", tz="UTC")),
    ("open", pa.int64()),
    ("high", pa.int64()),
    ("low", pa.int64()),
    ("close", pa.int64()),
    # Text keeps the volume exact, while a float column would not.
    ("volume", pa.string()),
]

# KeyError and InvalidOperation appear when the file was not written by this program.
READ_ERRORS = (OSError, pa.ArrowException, KeyError, InvalidOperation)


class StorageError(Exception):
    """A problem while saving or reading price bars."""


def get_history_path(data_folder: Path, source: str, symbol: str, bar_size: str) -> Path:
    """Return the path of the file for one coin and bar size."""
    # A slash in the file name would create another folder.
    file_name = f"{symbol.replace('/', '-')}_{bar_size}.parquet"
    return data_folder / "history" / source / file_name


def save_bars(path: Path, instrument: Instrument, bar_size: str, bars: Iterable[Bar]) -> int:
    """Save all bars to a file and return how many were saved."""
    temporary_path = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        saved_count = write_file(temporary_path, create_schema(instrument, bar_size), bars)
        if saved_count == 0:
            raise StorageError(f"There are no bars to save for {instrument.symbol}")
        # The real file is only replaced now, when the new one is complete.
        os.replace(temporary_path, path)
    except OSError as error:
        raise StorageError(f"Could not save the bars to {path}: {error}") from error
    finally:
        # After a successful rename there is nothing left to remove.
        temporary_path.unlink(missing_ok=True)
    return saved_count


def create_schema(instrument: Instrument, bar_size: str) -> pa.Schema:
    """Describe the columns and add the details of the coin as metadata."""
    metadata = {
        "symbol": instrument.symbol,
        "source": instrument.source,
        "price_step": str(instrument.price_step),
        "amount_step": str(instrument.amount_step),
        "bar_size": bar_size,
    }
    return pa.schema(COLUMNS, metadata=metadata)


def write_file(path: Path, schema: pa.Schema, bars: Iterable[Bar]) -> int:
    """Write the bars block by block and return how many were written."""
    written_count = 0
    with pq.ParquetWriter(path, schema) as writer:
        for block in batched(bars, BLOCK_SIZE):
            rows = [create_row(bar) for bar in block]
            writer.write_batch(pa.RecordBatch.from_pylist(rows, schema=schema))
            written_count += len(rows)
    return written_count


def create_row(bar: Bar) -> dict:
    """Turn a bar into one row of the file."""
    return {
        "time": bar.time,
        "open": bar.open,
        "high": bar.high,
        "low": bar.low,
        "close": bar.close,
        "volume": str(bar.volume),
    }


def read_instrument(path: Path) -> Instrument:
    """Read the details of the coin from a file."""
    check_file_exists(path)
    try:
        # A file without metadata gives None here.
        metadata = pq.read_schema(path).metadata or {}
        return Instrument(
            symbol=metadata[b"symbol"].decode(),
            source=metadata[b"source"].decode(),
            price_step=Decimal(metadata[b"price_step"].decode()),
            amount_step=Decimal(metadata[b"amount_step"].decode()),
        )
    except READ_ERRORS as error:
        raise create_read_error(path) from error


def read_bars(path: Path) -> Iterator[Bar]:
    """Read the bars from a file and give them back one by one."""
    symbol = read_instrument(path).symbol
    try:
        with pq.ParquetFile(path) as file:
            for block in file.iter_batches(batch_size=BLOCK_SIZE):
                for row in block.to_pylist():
                    yield create_bar(row, symbol)
    except READ_ERRORS as error:
        raise create_read_error(path) from error


def create_bar(row: dict, symbol: str) -> Bar:
    """Turn one row of the file back into a bar."""
    return Bar(
        symbol=symbol,
        time=row["time"].astimezone(UTC),
        open=row["open"],
        high=row["high"],
        low=row["low"],
        close=row["close"],
        volume=Decimal(row["volume"]),
    )


def check_file_exists(path: Path) -> None:
    """Raise StorageError if there is no file at the path."""
    if not path.is_file():
        raise StorageError(f"Price file not found: {path}")


def create_read_error(path: Path) -> StorageError:
    """Create the error for a file that cannot be read."""
    return StorageError(f"{path} is broken or is not a price file of this program")
