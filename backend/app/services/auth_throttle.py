"""Bound authentication attempts before password hashing or account creation."""

from hashlib import sha256
from math import ceil
from threading import Lock
from time import monotonic

from redis.asyncio import Redis


class AuthThrottle:
    """Fixed windows, with optional shared counters for multiple workers."""

    _REDIS_CONSUME = """
    local ttl = redis.call('PTTL', KEYS[1])
    if ttl < 0 then
        redis.call('SET', KEYS[1], 1, 'PX', ARGV[2])
        return 0
    end
    if tonumber(redis.call('GET', KEYS[1])) >= tonumber(ARGV[1]) then
        return math.max(1, ttl)
    end
    redis.call('INCR', KEYS[1])
    return 0
    """

    def __init__(self, redis_url: str | None = None, *, clock=monotonic):
        self._redis = Redis.from_url(
            redis_url, socket_connect_timeout=1, socket_timeout=1,
        ) if redis_url else None
        self._clock = clock
        self._lock = Lock()
        self._windows: dict[str, tuple[float, int]] = {}
        self._next_cleanup = 0.0

    async def consume(self, action: str, source: str, limit: int, seconds: int, *, username: str = "") -> int:
        digest = sha256(f"{source}\0{username}".encode()).hexdigest()
        key = f"ai-sale:auth:v1:{action}:{digest}"
        if self._redis is not None:
            delay_ms = await self._redis.eval(self._REDIS_CONSUME, 1, key, limit, seconds * 1000)
            return ceil(delay_ms / 1000)

        with self._lock:
            now = self._clock()
            if now >= self._next_cleanup:
                self._windows = {key: entry for key, entry in self._windows.items() if entry[0] > now}
                self._next_cleanup = now + 10
            deadline, count = self._windows.get(key, (0.0, 0))
            if deadline <= now:
                if key not in self._windows and len(self._windows) >= 20_000:
                    return max(1, ceil(self._next_cleanup - now))
                deadline, count = now + seconds, 0
            if count >= limit:
                return max(1, ceil(deadline - now))
            self._windows[key] = (deadline, count + 1)
            return 0

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
