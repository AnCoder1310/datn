import { request } from '../api/client.js';

const eventTypes = new Set([
  'notification.changed', 'chat.message', 'chat.receipt', 'chat.typing',
  'crm.changed', 'lead.created', 'lead.transferred', 'agenda.changed',
  'practice.changed', 'manager.changed', 'presence.changed',
]);
const entityTypes = new Set(['notifications', 'conversation', 'customer', 'lead', 'agenda', 'practice', 'manager', 'advisor']);

export function isLiveEvent(event) {
  return event?.version === 1 && typeof event.event_id === 'string'
    && eventTypes.has(event.event_type) && entityTypes.has(event.entity_type)
    && (event.entity_id == null || typeof event.entity_id === 'string')
    && (event.recipient == null || typeof event.recipient === 'string')
    && (event.cursor == null || Number.isSafeInteger(event.cursor) && event.cursor > 0)
    && typeof event.timestamp === 'string' && event.payload != null && !Array.isArray(event.payload)
    && typeof event.payload === 'object'
    && Object.entries(event.payload).every(([key, value]) => (key === 'state' && typeof value === 'string')
      || (key === 'seq' && Number.isSafeInteger(value)));
}

export class LiveClient {
  constructor({ connect, recover, emit }) {
    this.connect = connect;
    this.recover = recover;
    this.emit = emit;
    this.activity = null;
  }

  start(owner = null) {
    this.stop();
    this.attempts = 0;
    this.owner = owner;
    const controller = new AbortController();
    this.controller = controller;
    this.cursor = null;
    queueMicrotask(() => {
      if (this.controller === controller && !controller.signal.aborted) this.open();
    });
  }

  stop() {
    this.controller?.abort();
    this.controller = null;
    clearTimeout(this.retry);
    this.cleanupSocket();
    this.cursor = null;
    this.activity = null;
  }

  cleanupSocket() {
    clearInterval(this.heartbeat);
    if (this.socket) {
      const socket = this.socket;
      socket.onclose = null;
      socket.onmessage = null;
      if (socket.readyState === 0) socket.onopen = () => socket.close();
      else socket.close();
      this.socket = null;
    }
    this.connected = false;
  }

  open() {
    let socket;
    try { socket = this.connect(); } catch { this.reconnect(); return; }
    this.socket = socket;
    this.connected = false;
    this.lastPong = Date.now();
    let syncing = false;
    let pending = [];
    const scope = this.controller.signal;
    const current = () => this.socket === socket && !scope.aborted;
    socket.onclose = () => { if (current()) this.reconnect(); };
    socket.onmessage = async (input) => {
      if (!current()) return;
      let frame;
      try { frame = JSON.parse(input.data); } catch { return; }
      if (frame?.type === 'pong') { this.lastPong = Date.now(); return; }
      if (frame?.type === 'ready' && Number.isSafeInteger(frame.cursor) && !syncing && !this.connected) {
        if (this.owner && frame.recipient !== this.owner) {
          this.identityChanged();
          return;
        }
        syncing = true;
        try {
          await this.synchronize(frame.cursor, scope, current);
          if (!current()) return;
          for (const event of pending) this.deliver(event);
          pending = [];
          this.connected = true;
          this.attempts = 0;
          this.lastPong = Date.now();
          if (this.activity) this.send({ type: 'presence', activity: this.activity });
          this.emit({ event_type: 'live.ready' });
        } catch (error) {
          if (current()) {
            if ([401, 403].includes(error.status)) this.stop();
            else this.reconnect();
          }
        } finally {
          syncing = false;
        }
      } else if (frame?.type === 'event' && isLiveEvent(frame.event)) {
        if (this.connected) this.deliver(frame.event);
        else if (pending.length < 256) pending.push(frame.event);
        else this.reconnect();
      }
    };
    this.heartbeat = setInterval(() => {
      if (!current()) return;
      if (Date.now() - this.lastPong > 45000) this.reconnect();
      else this.send({ type: 'ping' });
    }, 18000);
  }

  async synchronize(head, signal, current) {
    if (this.cursor == null) { this.cursor = head; return; }
    for (let page = 0; page < 20; page += 1) {
      const result = await this.recover(this.cursor, signal);
      if (!current()) return;
      if (!Number.isSafeInteger(result?.cursor) || !Array.isArray(result.events)) throw new Error('Invalid live cursor');
      if (this.owner && result.recipient !== this.owner) { this.identityChanged(); return; }
      for (const event of result.events) if (isLiveEvent(event)) this.deliver(event);
      this.cursor = result.reset ? result.cursor : Math.max(this.cursor, result.cursor);
      if (result.reset || !result.more) return;
    }
    // REST reload on ready reconciles a long outage without replaying already delivered events.
    this.cursor = Math.max(head, this.cursor);
  }

  identityChanged() {
    this.stop();
    this.emit({ event_type: 'live.identity_changed' });
  }

  deliver(event) {
    if (event.cursor != null) {
      if (event.cursor <= this.cursor) return;
      this.cursor = event.cursor;
    }
    this.emit(event);
  }

  send(value) {
    if (this.socket?.readyState === 1) this.socket.send(JSON.stringify(value));
  }

  setActivity(activity) {
    this.activity = activity;
    if (activity && this.connected) this.send({ type: 'presence', activity });
  }

  reconnect() {
    this.cleanupSocket();
    clearTimeout(this.retry);
    if (this.controller && !this.controller.signal.aborted) {
      const delay = Math.min(30000, 500 * 2 ** Math.min(this.attempts++, 6));
      this.retry = setTimeout(() => this.open(), delay + Math.random() * 250);
    }
  }
}

export const LIVE_EVENT = 'ai-sale:live';
export const liveClient = new LiveClient({
  connect: () => {
    const url = new URL('/api/v1/live/ws', window.location.href);
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
    return new WebSocket(url);
  },
  recover: (cursor, signal) => request(`/live/events?after=${cursor}`, { signal }),
  emit: (event) => window.dispatchEvent(new CustomEvent(LIVE_EVENT, { detail: event })),
});
