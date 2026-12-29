"""Limit how many requests are sent in one minute."""

import time

SECONDS_PER_MINUTE = 60


class RateLimiter:
    """Keep an even pause between requests."""

    def __init__(self, max_requests_per_minute: int) -> None:
        """Calculate the pause that keeps the requests under the limit."""
        self.pause = SECONDS_PER_MINUTE / max_requests_per_minute
        self.last_request_time: float | None = None

    def wait(self) -> None:
        """Sleep until the next request is allowed."""
        # monotonic() never jumps, even when the clock of the computer is changed.
        if self.last_request_time is not None:
            next_request_time = self.last_request_time + self.pause
            remaining_time = next_request_time - time.monotonic()
            if remaining_time > 0:
                time.sleep(remaining_time)
        self.last_request_time = time.monotonic()
