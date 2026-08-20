"""
ocsp/rate_limiter.py — Redis-based IP rate limiter.

Uses the sliding-window counter pattern: each key is the IP address with a
TTL of 60 seconds. Every request increments the counter. If the counter
exceeds MAX_REQUESTS the request is blocked and a Retry-After header is set.
"""

import logging
import os
from typing import Tuple

import redis

logger = logging.getLogger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
MAX_REQUESTS = int(os.getenv("RATE_LIMIT_MAX", "100"))   # per window
WINDOW_SECONDS = int(os.getenv("RATE_LIMIT_WINDOW", "60"))

# Shared Redis connection pool (thread-safe)
_redis_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    """Lazily initialise and return the Redis client."""
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.from_url(REDIS_URL, decode_responses=True)
    return _redis_client


def check_rate_limit(ip_address: str) -> Tuple[bool, int]:
    """
    Check whether the given IP address has exceeded its request quota.

    Uses INCR + EXPIRE to implement a fixed-window counter:
    - The counter key is 'ocsp:rate:<ip>'
    - On the first request in the window, the counter is set to 1 and the
      TTL is set to WINDOW_SECONDS (60 s).
    - Subsequent requests increment the counter atomically.
    - If the counter exceeds MAX_REQUESTS the caller receives allowed=False.

    Args:
        ip_address: The client IP address extracted from the HTTP request.

    Returns:
        (allowed: bool, requests_remaining: int)
    """
    try:
        client = get_redis()
        key = f"ocsp:rate:{ip_address}"

        # Atomic pipeline: increment and set TTL if this is the first call
        pipe = client.pipeline()
        pipe.incr(key)               # returns new count
        pipe.ttl(key)                # returns remaining TTL (-1 or -2 means no TTL set)
        count, ttl = pipe.execute()

        # Set TTL only on the first request in a new window
        if ttl == -1:
            client.expire(key, WINDOW_SECONDS)

        remaining = max(0, MAX_REQUESTS - count)
        allowed = count <= MAX_REQUESTS

        if not allowed:
            logger.warning("Rate limit exceeded: ip=%s count=%d", ip_address, count)

        return allowed, remaining

    except redis.RedisError as exc:
        # If Redis is unavailable, fail open (allow the request) to avoid
        # blocking legitimate traffic when the rate limiter is down.
        logger.error("Redis error in rate limiter: %s — failing open", exc)
        return True, MAX_REQUESTS
