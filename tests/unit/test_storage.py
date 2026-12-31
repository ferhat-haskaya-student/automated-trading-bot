"""Tests for saving and reading price bars."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tradingbot import storage
from tradingbot.models import Bar, Instrument
from tradingbot.storage import (
    StorageError,
    calculate_file_hash,
    get_history_path,
    read_bars,
    read_instrument,
    read_time_range,
    save_bars,
)

BITCOIN = Instrument("BTC/USD", "alpaca", Decimal("0.000000001"), Decimal("0.000000001"))


def make_bars(count: int) -> list[Bar]:
    """Create bars with different times, prices, and volumes."""
    bars = []
    for number in range(count):
        bar_time = datetime(2025, 11, 1, tzinfo=UTC) + timedelta(minutes=number)
        price = 109585169000000 + number
        volume = Decimal(number) * Decimal("0.000000001")
        bars.append(Bar("BTC/USD", bar_time, price, price + 2, price - 1, price + 1, volume))
    return bars


def fail_after(bars: list[Bar], error: BaseException) -> Iterator[Bar]:
    """Give back the bars and then raise the error."""
    yield from bars
    raise error


def test_history_path_has_no_slash_from_the_symbol() -> None:
    """Check the path for one coin and bar size."""
    path = get_history_path(Path("data"), "alpaca", "BTC/USD", "1Min")
    assert path == Path("data/history/alpaca/BTC-USD_1Min.parquet")


def test_saved_bars_are_read_back_exactly(tmp_path: Path) -> None:
    """Check that more than one block gives the same bars and the same coin."""
    path = tmp_path / "new" / "bars.parquet"
    bars = make_bars(storage.BLOCK_SIZE + 5)
    assert save_bars(path, BITCOIN, "1Min", iter(bars)) == len(bars)
    assert list(read_bars(path)) == bars
    assert read_instrument(path) == BITCOIN
    assert list(path.parent.iterdir()) == [path]


def test_file_has_the_expected_columns_and_metadata(tmp_path: Path) -> None:
    """Check the column types, the blocks, and the bar size in the file."""
    path = tmp_path / "bars.parquet"
    save_bars(path, BITCOIN, "1Min", make_bars(storage.BLOCK_SIZE + 5))
    schema = pq.read_schema(path)
    assert schema.names == ["time", "open", "high", "low", "close", "volume"]
    assert schema.field("time").type.tz == "UTC"
    assert schema.field("open").type == pa.int64()
    assert schema.field("volume").type == pa.string()
    assert schema.metadata[b"bar_size"] == b"1Min"
    assert pq.read_metadata(path).num_row_groups == 2


@pytest.mark.parametrize("error", [RuntimeError("stopped"), KeyboardInterrupt()])
def test_error_in_the_middle_keeps_the_old_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    """Check that an error after the first written block changes nothing."""
    monkeypatch.setattr(storage, "BLOCK_SIZE", 2)
    path = tmp_path / "bars.parquet"
    save_bars(path, BITCOIN, "1Min", make_bars(3))
    old_content = path.read_bytes()
    with pytest.raises(type(error)):
        save_bars(path, BITCOIN, "1Min", fail_after(make_bars(5), error))
    assert path.read_bytes() == old_content
    assert list(tmp_path.iterdir()) == [path]


def test_no_bars_gives_error_and_no_file(tmp_path: Path) -> None:
    """Check that an empty download does not create a file."""
    with pytest.raises(StorageError, match="no bars to save for BTC/USD"):
        save_bars(tmp_path / "bars.parquet", BITCOIN, "1Min", [])
    assert list(tmp_path.iterdir()) == []


def test_file_that_cannot_be_replaced_gives_error(tmp_path: Path) -> None:
    """Check the error when the path cannot be used, here because it is a folder."""
    path = tmp_path / "bars.parquet"
    path.mkdir()
    with pytest.raises(StorageError, match="Could not save"):
        save_bars(path, BITCOIN, "1Min", make_bars(1))
    assert list(tmp_path.iterdir()) == [path]


def check_read_error(path: Path, expected_text: str) -> None:
    """Check that all read functions give a StorageError with the expected text."""
    with pytest.raises(StorageError, match=expected_text):
        read_instrument(path)
    with pytest.raises(StorageError, match=expected_text):
        list(read_bars(path))
    with pytest.raises(StorageError, match=expected_text):
        read_time_range(path)


def test_missing_file_gives_error(tmp_path: Path) -> None:
    """Check that a missing file is reported."""
    check_read_error(tmp_path / "bars.parquet", "not found")


def test_broken_file_gives_error(tmp_path: Path) -> None:
    """Check that a file with other content is reported."""
    path = tmp_path / "bars.parquet"
    path.write_text("this is not a price file")
    check_read_error(path, "is broken")


def test_parquet_file_of_another_program_gives_error(tmp_path: Path) -> None:
    """Check that a Parquet file without the details of a coin is reported."""
    path = tmp_path / "bars.parquet"
    pq.write_table(pa.table({"number": [1, 2]}), path)
    check_read_error(path, "is broken")


@pytest.mark.parametrize("count", [1, 5])
def test_time_range_is_the_first_and_the_last_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, count: int
) -> None:
    """Check the time range of a file with one bar and with more than one block."""
    monkeypatch.setattr(storage, "BLOCK_SIZE", 2)
    path = tmp_path / "bars.parquet"
    bars = make_bars(count)
    save_bars(path, BITCOIN, "1Min", bars)
    assert read_time_range(path) == (bars[0].time, bars[-1].time)


def test_file_hash_is_the_known_sha256(tmp_path: Path) -> None:
    """Check the hash of the text abc, which is a published example."""
    path = tmp_path / "file.txt"
    path.write_bytes(b"abc")
    expected_hash = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert calculate_file_hash(path) == expected_hash


def test_hash_of_a_missing_file_gives_error(tmp_path: Path) -> None:
    """Check that a missing file is reported."""
    with pytest.raises(StorageError, match="not found"):
        calculate_file_hash(tmp_path / "bars.parquet")
