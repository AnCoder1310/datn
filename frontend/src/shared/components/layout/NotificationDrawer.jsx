import { useState } from 'react';
import { liveApi } from '../../api/liveApi';
import { useLoad } from '../../hooks/useLoad';
import { CloseIcon, CheckIcon, BellIcon } from '../common/Icons';

const notificationTypes = {
  appointment: 'Lịch hẹn', assignment: 'Bài luyện tập được giao', advisor_changed: 'Đổi tư vấn viên',
  chat_message: 'Tin nhắn mới', lead_transferred: 'Bàn giao khách hàng', lead_unassigned: 'Khách hàng chờ phân công',
  manager_notice: 'Thông báo từ quản lý', public_consultation: 'Yêu cầu tư vấn', public_test_drive: 'Yêu cầu lái thử',
  roleplay_result: 'Kết quả luyện tập', showroom_changed: 'Đổi showroom',
};

export function NotificationPreferences({ kinds }) {
  const preferences = useLoad(liveApi.notificationPreferences, 'notification-preferences');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function save(kind, enabled) {
    setBusy(true);
    setError('');
    try {
      await liveApi.saveNotificationPreference(kind, enabled);
      preferences.setData(current => ({
        muted: enabled ? current.muted.filter(type => type !== kind) : [...current.muted, kind],
      }));
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  if (preferences.status === 'loading') return <p role="status">Đang tải tùy chọn…</p>;
  if (preferences.status === 'error') return <p role="alert">{preferences.error} <button type="button" onClick={preferences.reload}>Thử lại</button></p>;
  return <fieldset className="showroom-members" disabled={busy}>
    <legend>Loại thông báo nhận từ bây giờ</legend>
    {Object.entries(notificationTypes).filter(([kind]) => !kinds || kinds.includes(kind)).map(([kind, label]) => <label key={kind}>
      <input type="checkbox" checked={!preferences.data.muted.includes(kind)}
        onChange={event => { void save(kind, event.target.checked); }} />
      {label}
    </label>)}
    {error && <p role="alert">{error}</p>}
  </fieldset>;
}

export function NotificationBell({ count, onOpen }) {
  return <button type="button" className="icon-badge-btn" onClick={onOpen} aria-label={count ? `Thông báo, ${count} chưa đọc` : 'Thông báo'} title="Thông báo">
    <BellIcon style={{ width: 16, height: 16 }} />
    {count > 0 && <span className="notif-badge-pill">{count > 99 ? '99+' : count}</span>}
  </button>;
}

export function NotificationDrawer({ isOpen, onClose, notifications, count, error, more, unreadOnly, onFilter, onRetry, onMore, onMarkAllRead, onSelectNotification, onMarkUnread, onDismiss }) {
  if (!isOpen) return null;
  return <OpenNotificationDrawer {...{ onClose, notifications, count, error, more, unreadOnly, onFilter, onRetry,
    onMore, onMarkAllRead, onSelectNotification, onMarkUnread, onDismiss }} />;
}

function OpenNotificationDrawer({ onClose, notifications, count, error, more, unreadOnly, onFilter, onRetry, onMore,
  onMarkAllRead, onSelectNotification, onMarkUnread, onDismiss }) {
  const [editingPreferences, setEditingPreferences] = useState(false);
  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 100,
        backgroundColor: 'rgb(var(--color-shadow-rgb) / 0.4)',
        display: 'flex',
        justifyContent: 'flex-end',
      }}
      onClick={onClose}
    >
      <div role="dialog" aria-modal="true" aria-label="Thông báo hệ thống"
        onKeyDown={(event) => { if (event.key === 'Escape') onClose(); }}
        style={{
          width: '100%',
          maxWidth: 380,
          height: '100%',
          backgroundColor: 'var(--color-white)',
          boxShadow: '-8px 0 24px rgb(var(--color-shadow-rgb) / 0.08)',
          display: 'flex',
          flexDirection: 'column',
          animation: 'slideInRight 0.25s cubic-bezier(0.16, 1, 0.3, 1)',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          style={{
            padding: '20px 24px',
            borderBottom: '1px solid var(--color-border)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div>
            <h3 style={{ fontSize: '1.05rem', fontWeight: 700, color: 'var(--color-text-primary)' }}>Thông báo hệ thống</h3>
            <span style={{ fontSize: '0.75rem', color: 'var(--color-text-secondary)' }}>VinFast Sales Enablement Hub</span>
          </div>
          <button onClick={onClose} style={{ padding: 6, color: 'var(--color-text-secondary)' }} aria-label="Đóng">
            <CloseIcon style={{ width: 18, height: 18 }} />
          </button>
        </div>

        <div style={{ padding: '12px 24px', borderBottom: '1px solid var(--color-border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontSize: '0.78rem', color: 'var(--color-text-secondary)' }}>
            {count} thông báo chưa đọc
          </span>
          <button
            onClick={onMarkAllRead}
            disabled={!count}
            style={{ fontSize: '0.78rem', color: 'var(--color-text-primary)', fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 4 }}
          >
            <CheckIcon style={{ width: 12, height: 12 }} /> Đánh dấu đã đọc
          </button>
        </div>

        <div style={{ flex: 1, overflowY: 'auto', padding: '12px 16px' }}>
          <button type="button" className="sw-text-button" aria-expanded={editingPreferences}
            onClick={() => setEditingPreferences(open => !open)}>Tùy chọn thông báo</button>
          {editingPreferences && <NotificationPreferences />}
          <button type="button" className="sw-text-button" aria-pressed={unreadOnly} onClick={() => onFilter(!unreadOnly)}>
            Chỉ hiện thông báo chưa đọc
          </button>
          {!unreadOnly && notifications.some(item => item.read_at) && <button type="button" className="sw-text-button"
            onClick={() => { if (window.confirm('Xóa tất cả thông báo đã đọc khỏi danh sách của bạn?')) onDismiss(); }}>
            Xóa thông báo đã đọc
          </button>}
          {error && <p role="alert">{error} <button type="button" onClick={() => onRetry()}>Thử lại</button></p>}
          {!error && !notifications.length && <p>Chưa có thông báo.</p>}
          {notifications.map((item) => (
            <article key={item.id} style={{ marginBottom: 12 }}>
            <button type="button"
              onClick={() => onSelectNotification(item)}
              style={{
                width: '100%',
                textAlign: 'left',
                padding: '14px 16px',
                borderRadius: 10,
                backgroundColor: item.read_at ? 'var(--color-surface)' : 'var(--color-primary-soft)',
                border: item.read_at ? '1px solid var(--color-border)' : '1px solid var(--color-primary-border)',
                cursor: 'pointer',
                transition: 'all 0.2s',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 4 }}>
                <h4 style={{ fontSize: '0.85rem', fontWeight: item.read_at ? 600 : 700, color: 'var(--color-text-primary)' }}>
                  {!item.read_at && <span style={{ display: 'inline-block', width: 6, height: 6, borderRadius: '50%', backgroundColor: 'var(--color-aqua-primary)', marginRight: 6 }} />}
                  {item.title}
                </h4>
              </div>
              <p style={{ fontSize: '0.8rem', color: 'var(--color-text-secondary)', lineHeight: 1.4, marginBottom: 8 }}>{item.body}</p>
              <span style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)' }}>{new Date(item.created_at).toLocaleString('vi-VN')}</span>
            </button>
            <div className="showroom-actions">
              {item.read_at && <button type="button" className="sw-text-button" onClick={() => onMarkUnread(item.id)}
                aria-label={`Đánh dấu chưa đọc: ${item.title}`}>Đánh dấu chưa đọc</button>}
              <button type="button" className="sw-text-button" onClick={() => onDismiss(item.id)}
                aria-label={`Xóa thông báo: ${item.title}`}>Xóa</button>
            </div>
            </article>
          ))}
          {more && <button type="button" onClick={onMore}>Xem thêm thông báo</button>}
        </div>
      </div>
    </div>
  );
}
