import { useEffect, useRef, useState } from 'react';
import { liveApi } from '../api/liveApi';
import { liveClient } from './client';
import { useLiveEvent } from './useLiveEvent';

export function useChatSignals(id, incomingSeq, active) {
  const [state, setState] = useState(null);
  const [typing, setTyping] = useState(null);
  const typingTimer = useRef(null);
  const sentTyping = useRef({ id: null, at: 0 });

  useEffect(() => {
    if (!id || !active) return undefined;
    let disposed = false;
    liveApi.receipt(id).then((receipt) => {
      if (!disposed) setState({ id, receipt });
    }).catch(() => {});
    return () => { disposed = true; clearTimeout(typingTimer.current); };
  }, [id, active]);

  useEffect(() => {
    if (!id || !active || !incomingSeq) return undefined;
    const acknowledge = () => liveApi.acknowledge(id, incomingSeq, document.visibilityState === 'visible' && document.hasFocus()).catch(() => {});
    void acknowledge();
    window.addEventListener('focus', acknowledge);
    document.addEventListener('visibilitychange', acknowledge);
    return () => {
      window.removeEventListener('focus', acknowledge);
      document.removeEventListener('visibilitychange', acknowledge);
    };
  }, [active, id, incomingSeq]);

  useLiveEvent((event) => {
    if (event.event_type === 'live.ready') {
      liveApi.receipt(id).then((receipt) => setState({ id, receipt })).catch(() => {});
      if (incomingSeq) liveApi.acknowledge(id, incomingSeq, document.hasFocus() && document.visibilityState === 'visible').catch(() => {});
    } else if (event.entity_id === id && event.event_type === 'chat.receipt') {
      liveApi.receipt(id).then((receipt) => setState({ id, receipt })).catch(() => {});
    } else if (event.entity_id === id && event.event_type === 'chat.typing') {
      clearTimeout(typingTimer.current);
      setTyping(event.payload.state === 'typing' ? id : null);
      typingTimer.current = setTimeout(() => setTyping(null), 3500);
    }
  }, Boolean(id && active));

  function sendTyping(value) {
    if (!id || !active) return;
    if (!value) {
      if (sentTyping.current.id === id) liveClient.send({ type: 'typing', conversation_id: id, active: false });
      sentTyping.current = { id: null, at: 0 };
    } else if (sentTyping.current.id !== id || Date.now() - sentTyping.current.at > 2000) {
      sentTyping.current = { id, at: Date.now() };
      liveClient.send({ type: 'typing', conversation_id: id, active: true });
    }
  }

  return { receipt: state?.id === id ? state.receipt : null, typing: typing === id, sendTyping };
}

export function messageReceipt(peer, seq) {
  if (peer?.read_seq >= seq) return 'Đã xem';
  if (peer?.delivered_seq >= seq) return 'Đã nhận';
  return 'Đã gửi';
}
