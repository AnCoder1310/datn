import asyncio
import os
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine

from backend.app.realtime.events import EventStore
from backend.app.realtime.hub import LiveHub


@pytest.mark.asyncio
async def test_redis_cross_worker_fanout_and_sql_recovery(tmp_path):
    url = os.getenv("LIVE_TEST_REDIS_URL")
    if not url:
        pytest.skip("Set LIVE_TEST_REDIS_URL to a disposable Redis instance.")
    channel = f"test:ai-sale:{uuid4().hex}"
    database = f"sqlite:///{tmp_path / 'events.sqlite'}"
    store1, store2 = (EventStore(create_engine(database)) for _ in range(2))
    first, second = (LiveHub(store, url, channel) for store in (store1, store2))
    await first.start()
    await second.start()
    try:
        for _ in range(50):
            if first.broker_healthy and second.broker_healthy:
                break
            await asyncio.sleep(.05)
        assert first.broker_healthy and second.broker_healthy
        identity = SimpleNamespace(user_id="advisor", role="advisor")
        peer = second.register(identity)
        local = first.register(identity)
        wrong = second.register(SimpleNamespace(user_id="other", role="advisor"))
        await first.transient("chat.typing", "conversation", "c", "advisor", "typing")
        left = await asyncio.wait_for(local.queue.get(), 4)
        right = await asyncio.wait_for(peer.queue.get(), 4)
        assert left.event_id == right.event_id and right.cursor is None
        assert wrong.queue.empty()

        cursor = store1.head()
        await asyncio.to_thread(store1.record, "notification.changed", "notifications", recipient="advisor")
        saved = await asyncio.wait_for(peer.queue.get(), 4)
        assert saved.cursor > cursor
        assert store2.read(cursor, user=identity)[0][0].event_id == saved.event_id
        assert not store2.read(cursor, user=wrong.user)

        # Closing this broker does not interrupt durable updates to that worker.
        second.tasks[1].cancel()
        await asyncio.gather(second.tasks[1], return_exceptions=True)
        await asyncio.to_thread(store1.record, "practice.changed", "practice", "s1", recipient="advisor")
        recovered = await asyncio.wait_for(peer.queue.get(), 4)
        assert recovered.entity_id == "s1" and recovered.cursor > saved.cursor
    finally:
        await second.stop()
        await first.stop()
        store1.engine.dispose()
        store2.engine.dispose()
