import { useEffect, useRef } from 'react';
import { LIVE_EVENT } from './client.js';

export function useLiveEvent(handler, active = true) {
  const latest = useRef(handler);
  useEffect(() => { latest.current = handler; }, [handler]);
  useEffect(() => {
    if (!active) return undefined;
    const listener = ({ detail }) => latest.current(detail);
    window.addEventListener(LIVE_EVENT, listener);
    return () => window.removeEventListener(LIVE_EVENT, listener);
  }, [active]);
}
