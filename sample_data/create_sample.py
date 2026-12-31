"""Create made-up prices to try the backtest without an Alpaca account."""

import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from tradingbot.models import Bar, Instrument
from tradingbot.storage import save_bars

SAMPLE_PATH = Path(__file__).parent / "SAMPLE-USD_1Min.parquet"
SAMPLE_COIN = Instrument("SAMPLE/USD", "sample", Decimal("0.01"), Decimal("0.000000001"))
START_TIME = datetime(2025, 11, 1, tzinfo=UTC)
BAR_COUNT = 7 * 24 * 60
# The same seed gives the same prices every time.
SEED = 42

# With a price step of 0.01, all prices are whole numbers of cents.
START_PRICE = 10_000_000
MAX_PRICE_CHANGE = 6_000
MAX_EXTRA_RANGE = 1_500

# The price falls by about 6% within three minutes. With the sample settings, the bot holds coins
# at that moment, so the stop-loss sells them.
# The steps are in tenths of a percent, so 35 means 3.5%.
FALL_START = 5_500
FALL_STEPS = [35, 15, 10]


def create_bars() -> list[Bar]:
    """Create all bars, each one opening at the last close price."""
    generator = random.Random(SEED)
    bars = []
    open_price = START_PRICE
    for minute in range(BAR_COUNT):
        close_price = open_price + choose_price_change(generator, minute, open_price)
        bars.append(create_bar(generator, minute, open_price, close_price))
        open_price = close_price
    return bars


def choose_price_change(generator: random.Random, minute: int, open_price: int) -> int:
    """Return a small random change, or a large one during the sudden fall."""
    fall_minute = minute - FALL_START
    if 0 <= fall_minute < len(FALL_STEPS):
        return -(open_price * FALL_STEPS[fall_minute] // 1000)
    return generator.randint(-MAX_PRICE_CHANGE, MAX_PRICE_CHANGE)


def create_bar(generator: random.Random, minute: int, open_price: int, close_price: int) -> Bar:
    """Create one bar with a random high, low, and volume."""
    return Bar(
        symbol=SAMPLE_COIN.symbol,
        time=START_TIME + timedelta(minutes=minute),
        open=open_price,
        high=max(open_price, close_price) + generator.randint(0, MAX_EXTRA_RANGE),
        low=min(open_price, close_price) - generator.randint(0, MAX_EXTRA_RANGE),
        close=close_price,
        # The volume is between 0 and 2 coins.
        volume=generator.randint(0, 2_000_000_000) * SAMPLE_COIN.amount_step,
    )


def main() -> None:
    """Create the bars and save them next to this script."""
    saved_count = save_bars(SAMPLE_PATH, SAMPLE_COIN, "1Min", create_bars())
    print(f"Saved {saved_count} bars to {SAMPLE_PATH}")


if __name__ == "__main__":
    main()
