import { useEffect, useId, useRef } from 'react';

export function AdminDialog({ title, onClose, busy = false, className, descriptionId, children }) {
  const dialog = useRef(null);
  const titleId = useId();
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);
  return <dialog ref={dialog} className={className ? `admin-dialog ${className}` : 'admin-dialog'}
    aria-labelledby={titleId} aria-describedby={descriptionId}
    onCancel={event => { event.preventDefault(); if (!busy) onClose(); }}>
    <h2 id={titleId}>{title}</h2>
    {children}
  </dialog>;
}
