import asyncio

import pytest

from backend.app.services.auth_throttle import AuthThrottle


@pytest.mark.asyncio
async def test_attempt_windows_expire_and_admit_only_the_limit_under_concurrency():
    now = 0.0
    throttle = AuthThrottle(clock=lambda: now)

    async def consume():
        return await throttle.consume("login-pair", "192.0.2.10", 3, 60, username="advisor")

    decisions = await asyncio.gather(*(consume() for _ in range(10)))
    assert sorted(decisions) == [0] * 3 + [60] * 7
    now = 59.6
    assert await consume() == 1
    now = 60.0
    assert await consume() == 0


@pytest.mark.asyncio
async def test_redis_shares_attempt_limits_across_instances():
    import os
    from uuid import uuid4

    url = os.getenv("LIVE_TEST_REDIS_URL")
    if not url:
        pytest.skip("Set LIVE_TEST_REDIS_URL to a disposable Redis instance.")
    first, second = AuthThrottle(url), AuthThrottle(url)
    source = uuid4().hex
    try:
        results = await asyncio.gather(*(
            store.consume("login-pair", source, 3, 2, username="fixture")
            for store in (first, second) for _ in range(5)
        ))
        assert results.count(0) == 3
        assert all(0 <= delay <= 2 for delay in results)
        await asyncio.sleep(max(results) + 0.05)
        assert await second.consume("login-pair", source, 3, 2, username="fixture") == 0
    finally:
        await first.close()
        await second.close()
