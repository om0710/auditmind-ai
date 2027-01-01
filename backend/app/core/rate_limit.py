"""Fixed-window limiter. Uses Redis when configured, otherwise per-process memory."""

import logging
import time

from redis.asyncio import Redis

from app.core.config import get_settings
from app.core.errors import ApiError

log = logging.getLogger(__name__)
_memory: dict[tuple[str, int], int] = {}
_redis: Redis | None = None


def get_redis() -> Redis | None:
    global _redis
    url = get_settings().redis_url
    if url and _redis is None:
        _redis = Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1)
    return _redis


async def enforce_rate_limit(key: str, limit: int, window_seconds: int = 60) -> None:
    window = int(time.time() // window_seconds)
    count = None
    if redis := get_redis():
        try:
            name = f"rate:{key}:{window}"
            async with redis.pipeline() as pipe:
                count, _ = await pipe.incr(name).expire(name, window_seconds).execute()
        except Exception:
            log.warning("Redis unavailable; rate limiting in process memory")
    if count is None:
        for old in [k for k in _memory if k[1] < window]:
            del _memory[old]
        count = _memory[(key, window)] = _memory.get((key, window), 0) + 1
    if count > limit:
        raise ApiError(429, "Too many requests", "Wait a minute and try again.")


def reset_memory_limits() -> None:
    _memory.clear()
