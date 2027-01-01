from collections import defaultdict, deque
import math
from threading import Lock
import time

from fastapi import HTTPException, Request


def get_client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class SlidingWindowRateLimiter:
    """Rate limiter em memória por IP com suporte a múltiplas janelas (ex.: minuto e dia)."""

    def __init__(self, bucket: str, rules: list[tuple[int, int]]) -> None:
        self.bucket = bucket
        self.rules = rules  # [(max_requests, window_seconds), ...]
        self._hits: dict[tuple[str, int], deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def __call__(self, request: Request) -> None:
        ip = get_client_ip(request)
        now = time.monotonic()

        with self._lock:
            for max_requests, window_seconds in self.rules:
                key = (ip, window_seconds)
                timestamps = self._hits[key]
                cutoff = now - window_seconds

                while timestamps and timestamps[0] <= cutoff:
                    timestamps.popleft()

                if len(timestamps) >= max_requests:
                    retry_after = max(1, math.ceil(timestamps[0] + window_seconds - now))
                    period = "minuto" if window_seconds == 60 else "dia"
                    raise HTTPException(
                        status_code=429,
                        detail=(
                            f"Limite de requisições atingido ({max_requests}/{period}). "
                            f"Tente novamente em {retry_after}s."
                        ),
                        headers={"Retry-After": str(retry_after)},
                    )

            for _max_requests, window_seconds in self.rules:
                self._hits[(ip, window_seconds)].append(now)
