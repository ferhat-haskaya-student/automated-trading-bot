"""Tests for the pause between requests."""

import time

import pytest

from tradingbot.ratelimit import RateLimiter


class FakeClock:
    """A clock that only moves when the test or a sleep moves it."""

    def __init__(self) -> None:
        """Start at a fixed time without any sleeps."""
        self.now = 100.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        """Return the fake time."""
        return self.now

    def sleep(self, seconds: float) -> None:
        """Remember the sleep and move the time forward."""
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    """Replace the real time functions with a fake clock."""
    fake_clock = FakeClock()
    monkeypatch.setattr(time, "monotonic", fake_clock.monotonic)
    monkeypatch.setattr(time, "sleep", fake_clock.sleep)
    return fake_clock


def test_first_request_does_not_wait(clock: FakeClock) -> None:
    """Check that the first request starts at once."""
    RateLimiter(60).wait()
    assert clock.sleeps == []


def test_requests_have_an_even_pause(clock: FakeClock) -> None:
    """Check that 120 requests per minute give a pause of half a second."""
    limiter = RateLimiter(120)
    for _ in range(3):
        limiter.wait()
    assert clock.sleeps == [0.5, 0.5]


def test_only_the_remaining_time_is_waited(clock: FakeClock) -> None:
    """Check that time used by other work shortens the pause."""
    limiter = RateLimiter(60)
    limiter.wait()
    clock.now += 0.75
    limiter.wait()
    assert clock.sleeps == [0.25]


def test_no_wait_after_a_long_time(clock: FakeClock) -> None:
    """Check that there is no pause when enough time has passed."""
    limiter = RateLimiter(60)
    limiter.wait()
    clock.now += 5
    limiter.wait()
    assert clock.sleeps == []
