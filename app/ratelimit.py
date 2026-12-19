import hashlib
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from app.config import get_settings
from app.logging_setup import log_event

_hits: dict[str, deque] = defaultdict(deque)


def rate_limit(request: Request) -> None:
    limit = get_settings().rate_limit_per_minute
    if limit <= 0:
        return

    key = request.headers.get("x-api-key") or (
        request.client.host if request.client else "unknown"
    )
    now = time.monotonic()
    window = _hits[key]
    while window and now - window[0] > 60:
        window.popleft()

    if len(window) >= limit:
        retry_after = int(60 - (now - window[0])) + 1
        log_event(
            "rate_limited",
            client=hashlib.sha256(key.encode()).hexdigest()[:8],  # never log the key itself
            limit=limit,
        )
        raise HTTPException(
            status_code=429,
            detail=f"Too many requests. Try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )
    window.append(now)