"""One relay per worker, Redis wakeups and SQL recovery."""
import asyncio
import json
import logging
from collections import defaultdict
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import monotonic
from uuid import uuid4

from sqlalchemy import delete

from backend.app.realtime.chat import presence
from backend.app.realtime.events import Event

logger = logging.getLogger(__name__)


@dataclass(eq=False)
class Peer:
    user: object
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(128))
    overflow: asyncio.Event = field(default_factory=asyncio.Event)
    activity: str | None = None
    presence_id: str = field(default_factory=lambda: uuid4().hex)


class LiveHub:
    def __init__(self, store, redis_url=None, channel="ai-sale:live"):
        self.store = store
        self.redis_url = redis_url
        self.channel = channel
        self.peers = defaultdict(set)
        self.redis = None
        self.loop = None
        self.signal = asyncio.Event()
        self.tasks = []
        self.relay_healthy = False
        self.broker_healthy = False

    def wake(self):
        if self.loop is not None:
            with suppress(RuntimeError):
                self.loop.call_soon_threadsafe(self.signal.set)

    async def start(self):
        await asyncio.to_thread(self.store.initialize)
        self.initial_cursor = await asyncio.to_thread(self.store.head)
        self.loop = asyncio.get_running_loop()
        self.store.wake = self.wake
        self.tasks = [asyncio.create_task(self._relay())]
        if self.redis_url:
            from redis.asyncio import Redis
            self.redis = Redis.from_url(self.redis_url, socket_connect_timeout=2, socket_timeout=4)
            self.tasks.append(asyncio.create_task(self._listen()))

    async def stop(self):
        self.loop = None
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks.clear()
        if self.redis is not None:
            await self.redis.aclose()
            self.redis = None
        self.peers.clear()

    def register(self, user):
        group = self.peers[user.user_id]
        if len(group) >= 8:
            return None
        peer = Peer(user)
        group.add(peer)
        return peer

    def remove(self, peer):
        group = self.peers.get(peer.user.user_id)
        if group is not None:
            group.discard(peer)
            if not group:
                self.peers.pop(peer.user.user_id, None)

    def dispatch(self, event, recipient, role=None):
        groups = (self.peers.get(recipient, ()),) if recipient else self.peers.values()
        for group in groups:
            for peer in group:
                if recipient or str(peer.user.role) == role:
                    try:
                        peer.queue.put_nowait(event)
                    except asyncio.QueueFull:
                        peer.overflow.set()

    async def transient(self, event_type, entity_type, entity_id, recipient, state):
        event = Event(event_id=uuid4().hex, event_type=event_type, entity_type=entity_type, entity_id=entity_id,
                      timestamp=datetime.now(UTC), payload={"state": state})
        self.dispatch(event, recipient)
        await self._publish(json.dumps([self.store.publisher, recipient, event.model_dump_json()]), self.channel + ":transient")

    async def _publish(self, data, name):
        if self.redis is not None:
            try:
                await self.redis.publish(name, data)
            except Exception as exc:
                logger.warning("Live Redis publish unavailable (%s)", type(exc).__name__)

    async def _listen(self):
        while True:
            try:
                async with self.redis.pubsub(ignore_subscribe_messages=True) as subscription:
                    await subscription.subscribe(self.channel, self.channel + ":transient")
                    self.broker_healthy = True
                    while True:
                        message = await subscription.get_message(timeout=1)
                        if message is None or message["type"] != "message":
                            continue
                        if message["channel"].decode() == self.channel:
                            self.signal.set()
                        else:
                            publisher, recipient, payload = json.loads(message["data"])
                            if publisher != self.store.publisher:
                                self.dispatch(Event.model_validate_json(payload), recipient)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.broker_healthy = False
                logger.warning("Live Redis listener unavailable (%s)", type(exc).__name__)
                await asyncio.sleep(2)

    async def _relay(self):
        cursor = None
        last_prune = last_presence = monotonic()
        while True:
            try:
                if cursor is None:
                    cursor = self.initial_cursor
                # The durable relay also catches commits made by a worker that died before waking Redis.
                try:
                    await asyncio.wait_for(self.signal.wait(), timeout=1)
                except TimeoutError:
                    pass
                self.signal.clear()
                published = False
                while rows := await asyncio.to_thread(self.store.read, cursor):
                    for event, recipient, role, publisher in rows:
                        self.dispatch(event, recipient, role)
                        cursor = event.cursor
                        published |= publisher == self.store.publisher
                if published:
                    await self._publish("committed", self.channel)
                if monotonic() - last_presence >= 15:
                    await asyncio.to_thread(self.expire_presence)
                    last_presence = monotonic()
                if monotonic() - last_prune >= 300:
                    await asyncio.to_thread(self.store.prune)
                    last_prune = monotonic()
                self.relay_healthy = True
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.relay_healthy = False
                logger.warning("Live SQL relay unavailable (%s)", type(exc).__name__)
                await asyncio.sleep(2)

    def expire_presence(self):
        with self.store.engine.begin() as conn:
            expired = conn.execute(delete(presence).where(presence.c.expires <= datetime.now(UTC))
                                   .returning(presence.c.advisor_id))
            for advisor in set(expired.scalars()):
                self.store.append(conn, "presence.changed", "advisor", advisor, role="manager")
