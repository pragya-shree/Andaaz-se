"""Configurable per-user and per-IP rate limiting and daily quota safeguards."""

from collections import deque
from dataclasses import dataclass
import logging
import math
import threading
import time
from typing import Callable

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db, utc_now
from app.models.domain import RateLimitBucket

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    retry_after_seconds: int
    limit: int
    remaining: int


class InMemoryRateLimiter:
    """Thread-safe sliding-window rate limiter for single-process or fallback mode."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._windows: dict[str, deque[float]] = {}

    def clear(self) -> None:
        with self._lock:
            self._windows.clear()

    def check_and_consume(
        self,
        key: str,
        limit: int,
        window_seconds: int,
        now_monotonic: float | None = None,
    ) -> RateLimitDecision:
        if limit <= 0:
            return RateLimitDecision(
                allowed=False,
                retry_after_seconds=max(1, window_seconds),
                limit=0,
                remaining=0,
            )

        now = time.monotonic() if now_monotonic is None else now_monotonic
        cutoff = now - float(window_seconds)

        with self._lock:
            timestamps = self._windows.get(key)
            if timestamps is None:
                timestamps = deque()
                self._windows[key] = timestamps

            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) >= limit:
                oldest = timestamps[0]
                retry_after = max(1, int(math.ceil(oldest + window_seconds - now)))
                return RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=retry_after,
                    limit=limit,
                    remaining=0,
                )

            timestamps.append(now)
            return RateLimitDecision(
                allowed=True,
                retry_after_seconds=0,
                limit=limit,
                remaining=max(0, limit - len(timestamps)),
            )


_memory_limiter = InMemoryRateLimiter()


def clear_rate_limits() -> None:
    """Reset in-memory rate-limit counters (useful for isolated tests)."""
    _memory_limiter.clear()


def _consume_database_bucket(
    db: Session,
    bucket_key: str,
    limit: int,
    window_seconds: int,
    now_epoch: int,
) -> RateLimitDecision:
    window_start = (now_epoch // window_seconds) * window_seconds
    retry_after = max(1, window_start + window_seconds - now_epoch)

    # Try atomic increment within the current window first.
    inc_stmt = (
        update(RateLimitBucket)
        .where(
            RateLimitBucket.bucket_key == bucket_key,
            RateLimitBucket.window_start_epoch == window_start,
            RateLimitBucket.request_count < limit,
        )
        .values(
            request_count=RateLimitBucket.request_count + 1,
            updated_at=utc_now(),
        )
    )
    res = db.execute(inc_stmt)
    if res.rowcount and res.rowcount > 0:
        db.commit()
        existing = db.get(RateLimitBucket, bucket_key)
        used = existing.request_count if existing else 1
        return RateLimitDecision(
            allowed=True,
            retry_after_seconds=0,
            limit=limit,
            remaining=max(0, limit - used),
        )

    # If the bucket is missing or from an expired window, reset/create it safely.
    existing = db.get(RateLimitBucket, bucket_key)
    if existing is None:
        bucket = RateLimitBucket(
            bucket_key=bucket_key,
            window_start_epoch=window_start,
            request_count=1,
        )
        try:
            db.add(bucket)
            db.commit()
            return RateLimitDecision(
                allowed=True,
                retry_after_seconds=0,
                limit=limit,
                remaining=max(0, limit - 1),
            )
        except IntegrityError:
            db.rollback()
            # Concurrent worker inserted the row; retry atomic increment once.
            res_retry = db.execute(inc_stmt)
            if res_retry.rowcount and res_retry.rowcount > 0:
                db.commit()
                return RateLimitDecision(
                    allowed=True,
                    retry_after_seconds=0,
                    limit=limit,
                    remaining=0,
                )
            db.rollback()
            return RateLimitDecision(
                allowed=False,
                retry_after_seconds=retry_after,
                limit=limit,
                remaining=0,
            )

    if existing.window_start_epoch < window_start:
        reset_stmt = (
            update(RateLimitBucket)
            .where(
                RateLimitBucket.bucket_key == bucket_key,
                RateLimitBucket.window_start_epoch < window_start,
            )
            .values(
                window_start_epoch=window_start,
                request_count=1,
                updated_at=utc_now(),
            )
        )
        res_reset = db.execute(reset_stmt)
        db.commit()
        if res_reset.rowcount and res_reset.rowcount > 0:
            return RateLimitDecision(
                allowed=True,
                retry_after_seconds=0,
                limit=limit,
                remaining=max(0, limit - 1),
            )

    return RateLimitDecision(
        allowed=False,
        retry_after_seconds=retry_after,
        limit=limit,
        remaining=0,
    )


def enforce_rate_limit(
    *,
    scope: str,
    subject_key: str,
    limit: int,
    window_seconds: int,
    settings: Settings,
    db: Session | None = None,
) -> RateLimitDecision:
    """Enforce a rate limit or fail safely if the storage backend is unavailable."""
    if not settings.rate_limit_enabled:
        return RateLimitDecision(
            allowed=True, retry_after_seconds=0, limit=limit, remaining=limit
        )

    full_key = f"{scope}:{subject_key}"[:200]
    backend = settings.rate_limit_backend.strip().lower()

    if backend == "database" and db is not None:
        try:
            decision = _consume_database_bucket(
                db=db,
                bucket_key=full_key,
                limit=limit,
                window_seconds=window_seconds,
                now_epoch=int(time.time()),
            )
        except SQLAlchemyError as exc:
            db.rollback()
            logger.warning(
                "Database rate limiter unavailable (%s); falling back safely.",
                type(exc).__name__,
            )
            # Fail safely without locking out legitimate users when limiter backend degrades.
            decision = _memory_limiter.check_and_consume(
                key=full_key,
                limit=limit,
                window_seconds=window_seconds,
            )
    else:
        decision = _memory_limiter.check_and_consume(
            key=full_key,
            limit=limit,
            window_seconds=window_seconds,
        )

    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Rate limit exceeded for {scope}. "
                f"Please wait {decision.retry_after_seconds} seconds before trying again."
            ),
            headers={
                "Retry-After": str(decision.retry_after_seconds),
                "X-RateLimit-Limit": str(decision.limit),
                "X-RateLimit-Remaining": "0",
            },
        )
    return decision


def extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        first = forwarded.split(",", 1)[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def make_ip_rate_limit_dependency(
    scope: str,
    limit_getter: Callable[[Settings], int],
    window_seconds: int = 60,
) -> Callable[..., None]:
    def _dependency(
        request: Request,
        settings: Settings = Depends(get_settings),
        db: Session = Depends(get_db),
    ) -> None:
        enforce_rate_limit(
            scope=scope,
            subject_key=f"ip:{extract_client_ip(request)}",
            limit=limit_getter(settings),
            window_seconds=window_seconds,
            settings=settings,
            db=db,
        )

    return _dependency
