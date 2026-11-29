import { useEffect, useId, useRef } from 'react';

export function TrainingTranscript({ messages, selection, transcriptRef }) {
  const selected = useRef(null);
  const heading = useId();

  useEffect(() => {
    if (!selection || !selected.current) return;
    selected.current.focus({ preventScroll: true });
    selected.current.scrollIntoView?.({ block: 'nearest' });
  }, [selection]);

  return (
    <section className="ap-card training-transcript" aria-labelledby={heading} ref={transcriptRef} tabIndex={-1}>
      <h2 id={heading}>Hội thoại đã lưu</h2>
      {selection?.criterion && <p>Tiêu chí đang xem · {selection.criterion}</p>}
      {!messages.length && <p>Phiên này chưa có tin nhắn trong hội thoại.</p>}
      <ol className="ap-saved-chat">
        {messages.map((message) => {
          const quote = selection?.message_id === message.message_id ? selection.quote : null;
          const match = quote ? message.content.indexOf(quote) : -1;
          const time = message.timestamp || message.created_at;
          return (
            <li key={message.message_id} ref={match >= 0 ? selected : null} tabIndex={match >= 0 ? -1 : undefined}
              className={message.role === 'advisor' ? 'ap-from-advisor' : ''}>
              <span className="ap-saved-who">{message.role === 'advisor' ? 'Tư vấn viên' : 'Khách hàng'}</span>
              {time && !Number.isNaN(Date.parse(time)) && <time dateTime={time}>{new Date(time).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}</time>}
              <div className="ap-saved-bubble">{match >= 0
                ? <>{message.content.slice(0, match)}<mark>{quote}</mark>{message.content.slice(match + quote.length)}</>
                : message.content}</div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
