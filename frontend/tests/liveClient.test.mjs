import test from 'node:test';
import assert from 'node:assert/strict';
import { LiveClient, isLiveEvent } from '../src/shared/realtime/client.js';

const time = '2026-01-01T10:00:00Z';
const event = (cursor, kind = 'notification.changed') => ({
  version: 1, cursor, event_id: `event-${cursor}`, event_type: kind, entity_type: 'notifications',
  entity_id: null, timestamp: time, payload: {},
});
const frame = (value) => ({ data: JSON.stringify(value) });

class Socket {
  readyState = 1;
  sent = [];
  send(data) { this.sent.push(JSON.parse(data)); }
  close() { this.readyState = 3; }
}

test('WebSocket ignores malformed events and keeps one ordered cursor per session', async (t) => {
  const socket = new Socket();
  const items = [];
  const client = new LiveClient({ connect: () => socket, emit: (item) => items.push(item) });
  t.after(() => client.stop());
  client.start();
  client.setActivity('available');
  await Promise.resolve();
  await socket.onmessage(frame({ type: 'ready', cursor: 3 }));
  await socket.onmessage(frame({ type: 'event', event: event(4) }));
  await socket.onmessage(frame({ type: 'event', event: event(4) }));
  await socket.onmessage(frame({ type: 'event', event: { ...event(5), payload: { body: 'invalid' } } }));
  await socket.onmessage(frame({ type: 'event', event: event(6) }));
  assert.equal(isLiveEvent({ ...event(3), version: 2 }), false);
  assert.deepEqual(items.map((item) => item.cursor), [undefined, 4, 6]);
  assert.deepEqual(socket.sent, [{ type: 'presence', activity: 'available' }]);
  client.stop();
  assert.equal(socket.readyState, 3);
  assert.equal(socket.onmessage, null);
});

test('reconnect replays missed items before queued live traffic and removes duplicates', async (t) => {
  const sockets = [];
  const items = [];
  let release;
  const client = new LiveClient({
    connect: () => { const socket = new Socket(); sockets.push(socket); return socket; },
    recover: (after) => {
      assert.equal(after, 4);
      return new Promise((resolve) => { release = resolve; });
    },
    emit: (item) => items.push(item),
  });
  t.after(() => client.stop());
  client.start();
  await Promise.resolve();
  const [old] = sockets;
  await old.onmessage(frame({ type: 'ready', cursor: 3 }));
  await old.onmessage(frame({ type: 'event', event: event(4) }));
  old.onclose();
  assert.ok(client.retry);
  clearTimeout(client.retry);
  client.open();
  const [, current] = sockets;
  const syncing = current.onmessage(frame({ type: 'ready', cursor: 6 }));
  await current.onmessage(frame({ type: 'event', event: event(6) }));
  await current.onmessage(frame({ type: 'event', event: event(7) }));
  release({ events: [event(5), event(6)], cursor: 6, more: false });
  await syncing;
  assert.deepEqual(items.filter((item) => item.cursor).map((item) => item.cursor), [4, 5, 6, 7]);
});

test('a socket authenticated as a different tab account stops before loading events', async () => {
  const socket = new Socket();
  const items = [];
  const client = new LiveClient({ connect: () => socket, emit: (item) => items.push(item) });
  client.start('advisor-a');
  await Promise.resolve();
  await socket.onmessage(frame({ type: 'ready', cursor: 10, recipient: 'advisor-b' }));
  assert.equal(socket.readyState, 3);
  assert.deepEqual(items, [{ event_type: 'live.identity_changed' }]);
});

test('discarded setup does not open a socket and a pending handshake closes once open', async (t) => {
  const socket = new Socket();
  socket.readyState = 0;
  const connect = t.mock.fn(() => socket);
  const client = new LiveClient({ connect, emit() {} });
  client.start('advisor-a');
  client.stop();
  client.start('advisor-a');
  await Promise.resolve();
  assert.equal(connect.mock.callCount(), 1);
  client.stop();
  assert.equal(socket.readyState, 0);
  socket.onopen();
  assert.equal(socket.readyState, 3);
});
