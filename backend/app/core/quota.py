"""Per-IP daily quotas for public demo cost endpoints.

The demo is intentionally public (no login), so the routes that spend
model API money are bounded by a simple in-memory daily counter per
client IP, on top of the existing slowapi rate limits. Limits are
env-configurable via settings. In-memory state resets on restart and
is per-process; that is acceptable for a demo cost cap, not a billing
control. Move to Redis/DB counters before paid multi-tenant use.
"""
import threading
from collections import defaultdict
from datetime import date, timezone, datetime

from fastapi import HTTPException, Request, status

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger("quota")

_lock = threading.Lock()
_counts: dict = defaultdict(int)  # (day_iso, bucket, ip) -> count


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip() or "unknown"
    return request.client.host if request.client else "unknown"


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def check_and_increment(request: Request, bucket: str, daily_limit: int) -> None:
    """Raise 429 when today's quota for this IP/bucket is exhausted."""
    if daily_limit <= 0:
        return  # quota disabled by configuration
    key = (_today(), bucket, _client_ip(request))
    with _lock:
        # Drop stale days so the dict cannot grow unbounded.
        today = key[0]
        for stale in [k for k in _counts if k[0] != today]:
            del _counts[stale]
        if _counts[key] >= daily_limit:
            logger.warning(
                "daily_quota_exceeded", bucket=bucket, ip=key[2], limit=daily_limit
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    "Daily demo limit reached for this network. "
                    "Please try again tomorrow, or contact the platform "
                    "owner for higher limits."
                ),
            )
        _counts[key] += 1


def enforce_run_quota(request: Request) -> None:
    check_and_increment(request, "security_test_run", settings.DEMO_DAILY_RUN_QUOTA)


def enforce_variant_quota(request: Request) -> None:
    check_and_increment(request, "variant_generate", settings.DEMO_DAILY_VARIANT_QUOTA)


def reset_quotas() -> None:
    """Test helper: clear all counters."""
    with _lock:
        _counts.clear()
