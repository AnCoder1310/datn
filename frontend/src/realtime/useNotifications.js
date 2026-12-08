import { useCallback, useEffect, useRef, useState } from 'react';
import { liveApi } from '../api/liveApi';
import { useLiveEvent } from './useLiveEvent';

const initial = { owner: null, items: [], count: 0, more: false, error: '' };
export function useNotifications(owner, open) {
  const [state, setState] = useState(initial);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const generation = useRef(0);
  const reload = useCallback(async (history = open, offset = 0) => {
    if (!owner) return;
    const id = ++generation.current;
    try {
      const [count, rows] = await Promise.all([liveApi.unread(), history ? liveApi.notifications(offset, unreadOnly) : null]);
      if (generation.current !== id) return;
      setState((previous) => ({
        owner, count: count.count, error: '',
        items: rows ? (offset && previous.owner === owner
          ? [...new Map([...previous.items, ...rows].map((item) => [item.id, item])).values()] : rows)
          : previous.owner === owner ? previous.items : [],
        more: rows ? rows.length === 30 : previous.owner === owner && previous.more,
      }));
    } catch (error) {
      if (generation.current === id) setState((previous) => ({
        ...(previous.owner === owner ? previous : initial), owner, error: error.message,
      }));
    }
  }, [open, owner, unreadOnly]);

  useEffect(() => {
    void reload();
    return () => { generation.current += 1; };
  }, [reload]);

  useLiveEvent((event) => {
    if (event.event_type === 'notification.changed' || event.event_type === 'live.ready') void reload();
  }, Boolean(owner));

  async function mutate(action) {
    try {
      await action();
      await reload();
      return true;
    } catch (error) {
      setState((previous) => ({ ...(previous.owner === owner ? previous : initial), owner, error: error.message }));
      return false;
    }
  }

  const visible = state.owner === owner ? state : initial;
  return {
    ...visible, unreadOnly, setUnreadOnly, reload, next: () => reload(true, visible.items.length),
    mark: (id, read = true) => mutate(() => id ? (read ? liveApi.markRead(id) : liveApi.markUnread(id)) : liveApi.markAll()),
    dismiss: id => mutate(() => liveApi.dismiss(id)),
  };
}
