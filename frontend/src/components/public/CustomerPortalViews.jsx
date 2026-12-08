import { useState } from 'react';
import { ArrowRight, CalendarDays, MessageCircle, ShieldCheck } from 'lucide-react';
import { NotificationPreferences } from '../layout/NotificationDrawer';
import { Modal } from '../common/Modal';
import { appointmentName, formatAppointment } from './customerPortalDates';

const statusLabels = {
  pending: 'Đã xác nhận', in_progress: 'Đang diễn ra', completed: 'Đã hoàn thành',
  cancelled: 'Đã hủy', withdrawn: 'Đã rút yêu cầu', requested: 'Chờ tư vấn viên xác nhận', processed: 'Đã tiếp nhận', waiting_assignment: 'Chờ phân công',
};
const byDate = (a, b) => new Date(a.starts_at) - new Date(b.starts_at);
const upcoming = (item) => ['pending', 'in_progress'].includes(item.status) && Date.parse(item.ends_at || item.starts_at) >= Date.now();

export function PortalAppointments({ appointments, requests, advisor, target, onEdit, onCancel, onChat, onBooking, onWithdraw }) {
  const [filter, setFilter] = useState('upcoming');
  const [detail, setDetail] = useState({ id: null, target: null });
  const detailId = detail.target === target ? detail.id : target?.appointmentId;
  const items = appointments.filter((item) => filter === 'all'
    || (filter === 'upcoming' ? upcoming(item) : item.status === filter)).sort(byDate);
  const selected = appointments.find((item) => item.id === detailId);
  const selectDetail = (id) => setDetail({ id, target });
  return <section>
    <div className="cp-page-title cp-title-actions"><div><h1>Lịch hẹn của bạn</h1><p>Lịch tư vấn, lái thử và các yêu cầu đã gửi.</p></div>
      <button type="button" className="cp-primary" onClick={() => onBooking('consultation')}><CalendarDays size={17} /> Đặt lịch tư vấn</button>
    </div>
    <div className="cp-filters">{[['upcoming', 'Sắp tới'], ['completed', 'Hoàn thành'], ['cancelled', 'Đã hủy'], ['all', 'Tất cả']].map(([value, label]) =>
      <button className="cp-secondary" type="button" key={value} aria-pressed={filter === value} onClick={() => setFilter(value)}>{label}</button>
    )}</div>
    <div className="cp-agenda-list">
      {items.map((item) => <article key={item.id} className="cp-panel cp-agenda-row">
        <span className="cp-square-icon"><CalendarDays size={21} /></span>
        <div><h2>{item.title}</h2><p>{formatAppointment(item.starts_at)}{item.location && ` · ${item.location}`}</p>
          {advisor && <p>Tư vấn viên · {advisor}</p>}</div>
        <span className="cp-status" data-status={item.status}>{statusLabels[item.status] || 'Đang cập nhật'}</span>
        <button type="button" className="cp-link" onClick={() => selectDetail(item.id)}>Chi tiết <ArrowRight size={16} /></button>
      </article>)}
      {!items.length && <p className="cp-panel cp-empty">Chưa có lịch hẹn trong mục này.</p>}
    </div>
    {!!requests.length && <section className="cp-requests">
      <h2>Yêu cầu đã gửi</h2>
      {requests.map((item) => <article className="cp-panel cp-agenda-row" key={item.id}>
        <span className="cp-square-icon"><MessageCircle size={20} /></span>
        <div><h3>{appointmentName(item.kind)} {item.model}</h3><p>{item.location || 'Chờ thống nhất địa điểm'} · Gửi lúc {formatAppointment(item.created_at)}</p>
          {item.preferred_day && <p>Mong muốn {/^\d{4}-\d{2}-\d{2}$/.test(item.preferred_day) ? item.preferred_day.split('-').reverse().join('/') : item.preferred_day}</p>}</div>
        <span className="cp-status" data-status={item.status}>{statusLabels[item.status]}</span>
        {item.can_withdraw && <button className="cp-secondary" type="button" onClick={() => onWithdraw(item)}>Rút yêu cầu</button>}
      </article>)}
    </section>}
    <Modal isOpen={Boolean(selected)} onClose={() => selectDetail(null)} title={selected?.title}>
      {selected && <div className="cp-details">
        <p>{formatAppointment(selected.starts_at)}{selected.ends_at && ` – ${formatAppointment(selected.ends_at)}`}</p>
        <p>{selected.location || 'Chưa cập nhật địa điểm'}</p>
        {advisor && <p>Tư vấn viên phụ trách · {advisor}</p>}
        <span className="cp-status">{statusLabels[selected.status]}</span>
        <div className="cp-actions">
          {selected.can_manage && <>
            <button className="cp-primary" type="button" onClick={() => { selectDetail(null); onEdit(selected); }}>Đổi lịch</button>
            <button className="cp-danger" type="button" onClick={() => { selectDetail(null); onCancel(selected); }}>Hủy lịch</button>
          </>}
          <button className="cp-secondary" type="button" onClick={() => { selectDetail(null); onChat(); }}>Nhắn tư vấn viên</button>
        </div>
      </div>}
    </Modal>
  </section>;
}

export function PortalAvatar({ name, version }) {
  return <span className="cp-avatar">{version
    ? <img src={`/api/v1/sales-copilot/customer/me/avatar?v=${encodeURIComponent(version)}`} alt="" />
    : name.trim().slice(0, 1).toUpperCase()}</span>;
}

export function PortalProfile({ currentUser, profile, onSave, onPassword, onAvatar }) {
  const [name, setName] = useState(currentUser.display_name);
  const [email, setEmail] = useState(profile?.email || '');
  const [phone, setPhone] = useState(profile?.phone || '');
  const [address, setAddress] = useState(profile?.address || '');
  const [needs, setNeeds] = useState(profile?.purchase_needs || '');
  const [password, setPassword] = useState({ current: '', next: '', repeat: '' });
  const [operation, setOperation] = useState('');
  const [notice, setNotice] = useState(null);
  async function updateAvatar(file) {
    setNotice(null);
    if (file?.size > 1024 * 1024) {
      setNotice({ text: 'Ảnh đại diện phải dưới 1 MB.', error: true });
      return;
    }
    setOperation('avatar');
    try {
      await onAvatar(file);
      setNotice({ text: file ? 'Đã cập nhật ảnh đại diện.' : 'Đã xóa ảnh đại diện.' });
    } catch (failure) {
      setNotice({ text: failure.message, error: true });
    } finally {
      setOperation('');
    }
  }
  async function save(event, kind) {
    event.preventDefault();
    if (operation) return;
    setNotice(null);
    setOperation(kind);
    try {
      if (kind === 'profile') {
        await onSave(name.trim(), { email: email.trim() || null, phone: phone.replace(/\s+/g, '') || null, purchase_needs: needs.trim() || null, address: address.trim() || null });
        setNotice({ text: 'Đã lưu thông tin cá nhân.' });
      } else {
        if (password.next !== password.repeat) throw new Error('Mật khẩu mới và xác nhận phải trùng nhau.');
        await onPassword(password.current, password.next);
      }
    } catch (failure) {
      setNotice({ text: failure.message, error: true });
    } finally {
      setOperation('');
    }
  }
  return <section>
    <div className="cp-page-title"><h1>Hồ sơ cá nhân</h1><p>Quản lý thông tin liên hệ và bảo mật tài khoản.</p></div>
    {notice && <p className={notice.error ? 'cp-error' : 'cp-summary'} role={notice.error ? 'alert' : 'status'}>{notice.text}</p>}
    <div className="cp-booking-grid">
      <form className="cp-panel cp-form" onSubmit={(event) => void save(event, 'profile')}>
        <div className="cp-profile-heading"><PortalAvatar name={currentUser.display_name} version={profile.avatar_version} /><div><h2>Thông tin liên hệ</h2><p>{currentUser.username}</p></div></div>
        <label>Ảnh đại diện <input type="file" accept="image/jpeg,image/png,image/webp" disabled={Boolean(operation)}
          onChange={(event) => { const file = event.target.files[0]; event.target.value = ''; if (file) void updateAvatar(file); }} /></label>
        {profile.avatar_version && <button className="cp-link" type="button" disabled={Boolean(operation)} onClick={() => void updateAvatar(null)}>Xóa ảnh đại diện</button>}
        <label>Họ và tên<input value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} autoComplete="name" /></label>
        <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={120} autoComplete="email" /></label>
        <label>Số điện thoại<input type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} maxLength={20} autoComplete="tel" /></label>
        <label>Địa chỉ<input value={address} onChange={(event) => setAddress(event.target.value)} maxLength={255} autoComplete="street-address" /></label>
        <label>Nhu cầu mua xe<textarea value={needs} onChange={(e) => setNeeds(e.target.value)} maxLength={500} rows={3} /></label>
        <button className="cp-primary" type="submit" disabled={Boolean(operation)}>{operation === 'profile' ? 'Đang lưu…' : 'Lưu thông tin'}</button>
      </form>
      <form className="cp-panel cp-form" onSubmit={(event) => void save(event, 'password')}>
        <h2><ShieldCheck size={20} /> Đổi mật khẩu</h2>
        {[['current', 'Mật khẩu hiện tại'], ['next', 'Mật khẩu mới'], ['repeat', 'Xác nhận mật khẩu mới']].map(([field, label]) =>
          <label key={field}>{label}<input type="password" autoComplete={field === 'current' ? 'current-password' : 'new-password'} required
            minLength={field === 'current' ? undefined : 12} maxLength={1024} value={password[field]} onChange={(e) => setPassword({ ...password, [field]: e.target.value })} /></label>)}
        <button className="cp-secondary" type="submit" disabled={Boolean(operation)}>{operation === 'password' ? 'Đang cập nhật…' : 'Đổi mật khẩu'}</button>
      </form>
    </div>
    <section className="cp-panel cp-profile-notifications"><h2>Cài đặt thông báo</h2><NotificationPreferences kinds={['appointment', 'chat_message', 'advisor_changed', 'showroom_changed']} /></section>
  </section>;
}
