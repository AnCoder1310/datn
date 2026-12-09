import { useEffect, useId, useRef } from 'react';
import { CloseIcon } from './Icons';

export function Modal({ isOpen, onClose, title, children, maxWidth = 640 }) {
  const dialog = useRef(null);
  const titleId = useId();

  useEffect(() => {
    if (!isOpen) return;
    const element = dialog.current;
    const overflow = document.body.style.overflow;
    element.showModal();
    document.body.style.overflow = 'hidden';
    return () => {
      element.close();
      document.body.style.overflow = overflow;
    };
  }, [isOpen]);

  if (!isOpen) return null;

  return (
    <dialog
      ref={dialog}
      className="app-modal"
      aria-labelledby={titleId}
      onCancel={event => { event.preventDefault(); onClose(); }}
      onClick={event => { if (event.target === event.currentTarget) onClose(); }}
      style={{ maxWidth }}
    >
      <div className="app-modal-content">
        <header className="app-modal-header">
          <h2 id={titleId}>{title}</h2>
          <button type="button" onClick={onClose} aria-label="Đóng" className="app-modal-close">
            <CloseIcon style={{ width: 18, height: 18 }} />
          </button>
        </header>
        <div className="app-modal-body">{children}</div>
      </div>
    </dialog>
  );
}
