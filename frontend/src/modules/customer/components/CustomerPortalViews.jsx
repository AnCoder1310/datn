import { useState } from 'react';
import { ArrowRight, LogOut, MessageCircle } from 'lucide-react';
import { NotificationPreferences } from '../../../shared/components/layout/NotificationDrawer';
import { Modal } from '../../../shared/components/common/Modal';
import { ModelStage, PortalAvatar } from './PortalChrome';
import { appointmentName, formatAppointment } from './customerPortalDates';

export { PortalAvatar };

const statusLabels = {
  pending: 'Đã xác nhận', in_progress: 'Đang diễn ra', completed: 'Đã hoàn thành',
  cancelled: 'Đã hủy', withdrawn: 'Đã rút yêu cầu', requested: 'Chờ tư vấn viên xác nhận', processed: 'Đã tiếp nhận', waiting_assignment: 'Chờ phân công',
};
const byDate = (a, b) => new Date(a.starts_at) - new Date(b.starts_at);
const upcoming = (item) => ['pending', 'in_progress'].includes(item.status) && Date.parse(item.ends_at || item.starts_at) >= Date.now();
const dayPart = new Intl.DateTimeFormat('vi-VN', { day: '2-digit', timeZone: 'Asia/Ho_Chi_Minh' });
const monthPart = new Intl.DateTimeFormat('vi-VN', { month: 'short', timeZone: 'Asia/Ho_Chi_Minh' });
const preferred = (value) => /^\d{4}-\d{2}-\d{2}$/.test(value) ? value.split('-').reverse().join('/') : value;

function DateMark({ value }) {
  const date = new Date(value);
  return <span className="lx-datemark" aria-hidden="true"><strong>{dayPart.format(date)}</strong><span>{monthPart.format(date)}</span></span>;
}

/* ---------- Layout ---------- */

const ACCOUNT_TABS = [['account', 'Tổng quan'], ['appointments', 'Lịch hẹn'], ['favorites', 'Xe quan tâm'], ['profile', 'Hồ sơ cá nhân']];

export function AccountLayout({ tab, onNavigate, currentUser, profile, onLogout, children }) {
  return <>
    <section className="lx-account-hero lx-dark">
      <div className="lx-wrap lx-account-hero-inner">
        <div className="lx-account-id">
          <PortalAvatar name={currentUser.display_name} version={profile?.avatar_version} large />
          <div><p className="lx-label">Tài khoản VinFast</p>
            <h1 className="lx-h1">Xin chào,<br /><span className="lx-thin">{currentUser.display_name}</span></h1></div>
        </div>
        <button type="button" className="lx-link" onClick={onLogout}><LogOut size={14} /> Đăng xuất</button>
      </div>
      <div className="lx-wrap">
        <nav className="lx-tabs lx-account-tabs" aria-label="Mục tài khoản">
          {ACCOUNT_TABS.map(([key, label]) => <button key={key} type="button" aria-current={tab === key ? 'page' : undefined} onClick={() => onNavigate(key)}>{label}</button>)}
          <button type="button" onClick={() => onNavigate('chat')}>Hội thoại</button>
        </nav>
      </div>
    </section>
    <section className="lx-section-tight lx-account-body"><div className="lx-wrap">{children}</div></section>
  </>;
}

/* ---------- Overview ---------- */

export function AccountOverview({ data, vehicles, unread, onNavigate, onModel, onBooking }) {
  const next = data.appointments.filter(upcoming).sort(byDate)[0];
  const openRequests = data.requests.filter((item) => ['requested', 'waiting_assignment'].includes(item.status));
  const history = [
    ...data.appointments.map((item) => ({ id: `a-${item.id}`, at: item.starts_at, title: item.title, detail: item.location, status: item.status })),
    ...data.requests.map((item) => ({ id: `r-${item.id}`, at: item.created_at, title: `${appointmentName(item.kind)} ${item.model || ''}`.trim(), detail: item.location || 'Chờ thống nhất địa điểm', status: item.status })),
  ].sort((a, b) => Date.parse(b.at) - Date.parse(a.at)).slice(0, 6);
  const saved = data.favorites.map((model) => vehicles.find((vehicle) => vehicle.model === model)).filter(Boolean);
  const conversations = [...(data.conversations || [])].sort((a, b) => Date.parse(b.sent_at || 0) - Date.parse(a.sent_at || 0)).slice(0, 4);

  return <div className="lx-overview">
    <dl className="lx-stats lx-reveal">
      <div><dt>Lịch sắp tới</dt><dd>{data.appointments.filter(upcoming).length}</dd></div>
      <div><dt>Yêu cầu đang xử lý</dt><dd>{openRequests.length}</dd></div>
      <div><dt>Xe quan tâm</dt><dd>{data.favorites.length}</dd></div>
      <div><dt>Tin nhắn chưa đọc</dt><dd>{unread}</dd></div>
    </dl>

    <div className="lx-overview-grid">
      <section className="lx-overview-block lx-reveal" aria-labelledby="lx-next-title">
        <p className="lx-label">Lịch hẹn tiếp theo</p>
        {next ? <>
          <div className="lx-next-appt"><DateMark value={next.starts_at} />
            <div><h2 id="lx-next-title" className="lx-h3">{next.title}</h2><p className="lx-muted">{formatAppointment(next.starts_at)}{next.location && ` · ${next.location}`}</p>
              <span className="lx-status" data-status={next.status}>{statusLabels[next.status]}</span></div></div>
          <button type="button" className="lx-link" onClick={() => onNavigate('appointments')}>Quản lý lịch hẹn <ArrowRight size={14} /></button>
        </> : <>
          <h2 id="lx-next-title" className="lx-h3">Chưa có lịch hẹn sắp tới</h2>
          <p className="lx-muted">Đặt lịch lái thử hoặc tư vấn tại showroom gần bạn.</p>
          <div className="lx-actions"><button type="button" className="lx-btn lx-btn--solid lx-btn--sm" onClick={() => onBooking('test_drive')}>Đặt lịch lái thử</button>
            <button type="button" className="lx-link" onClick={() => onBooking('consultation')}>Đặt lịch tư vấn</button></div>
        </>}
      </section>
      <section className="lx-overview-block lx-reveal" style={{ '--d': 1 }} aria-labelledby="lx-advisor-title">
        <p className="lx-label">Tư vấn viên</p>
        <div className="lx-next-appt"><span className="lx-avatar lx-avatar--lg lx-avatar--advisor">{data.advisor_name?.slice(0, 1).toUpperCase() || 'V'}</span>
          <div><h2 id="lx-advisor-title" className="lx-h3">{data.advisor_name || (data.assignment_pending ? 'Đang chờ phân công' : 'Chưa có tư vấn viên')}</h2>
            <p className="lx-muted">{data.showroom || 'Gửi yêu cầu để được kết nối với chuyên viên VinFast.'}</p></div></div>
        {data.advisor_name ? <button type="button" className="lx-link" onClick={() => onNavigate('chat')}><MessageCircle size={14} /> Nhắn tư vấn viên</button>
          : <button type="button" className="lx-link" onClick={() => onBooking('consultation')}>Yêu cầu tư vấn <ArrowRight size={14} /></button>}
      </section>
    </div>

    <section className="lx-overview-section" aria-labelledby="lx-saved-cars">
      <div className="lx-account-head"><div><p className="lx-label">Bộ sưu tập</p><h2 id="lx-saved-cars" className="lx-h2">Xe quan tâm</h2></div>
        <button type="button" className="lx-link" onClick={() => onNavigate(saved.length ? 'favorites' : 'vehicles')}>{saved.length ? 'Xem tất cả' : 'Khám phá xe'} <ArrowRight size={14} /></button></div>
      {saved.length ? <div className="lx-saved-strip">{saved.map((vehicle) => <button key={vehicle.model} type="button" className="lx-saved-car lx-zoom lx-reveal" onClick={() => onModel(vehicle)}>
        <ModelStage model={vehicle.model} light word={false} sizes="320px" /><strong>{vehicle.name}</strong><small>{vehicle.segment}</small>
      </button>)}</div> : <p className="lx-muted">Bạn chưa lưu mẫu xe nào. Nhấn biểu tượng trái tim trên mỗi mẫu xe để lưu lại.</p>}
    </section>

    <div className="lx-overview-grid">
      <section className="lx-overview-section" aria-labelledby="lx-chat-history">
        <div className="lx-account-head"><div><p className="lx-label">Lịch sử tư vấn</p><h2 id="lx-chat-history" className="lx-h3">Hội thoại gần đây</h2></div></div>
        {conversations.length ? <ul className="lx-history">{conversations.map((row, index) => <li key={row.id}>
          <button type="button" onClick={() => onNavigate('chat', { id: row.id })}>
            <span><strong>{conversations.length > 1 ? `Hội thoại ${index + 1}` : 'Hội thoại tư vấn'}</strong>{row.preview || 'Chưa có tin nhắn'}</span>
            {row.sent_at && <small>{formatAppointment(row.sent_at)}</small>}
          </button></li>)}</ul> : <p className="lx-muted">Chưa có hội thoại nào.</p>}
      </section>
      <section className="lx-overview-section" aria-labelledby="lx-booking-history">
        <div className="lx-account-head"><div><p className="lx-label">Lịch sử đặt lịch</p><h2 id="lx-booking-history" className="lx-h3">Lịch hẹn & yêu cầu</h2></div></div>
        {history.length ? <ul className="lx-history">{history.map((row) => <li key={row.id}>
          <button type="button" onClick={() => onNavigate('appointments')}>
            <span><strong>{row.title}</strong>{formatAppointment(row.at)}{row.detail ? ` · ${row.detail}` : ''}</span>
            <span className="lx-status" data-status={row.status}>{statusLabels[row.status] || 'Đang cập nhật'}</span>
          </button></li>)}</ul> : <p className="lx-muted">Chưa có lịch hẹn nào.</p>}
      </section>
    </div>
  </div>;
}

/* ---------- Appointments ---------- */

export function PortalAppointments({ appointments, requests, advisor, target, onEdit, onCancel, onChat, onBooking, onWithdraw }) {
  const [filter, setFilter] = useState('upcoming');
  const [detail, setDetail] = useState({ id: null, target: null });
  const detailId = detail.target === target ? detail.id : target?.appointmentId;
  const items = appointments.filter((item) => filter === 'all'
    || (filter === 'upcoming' ? upcoming(item) : item.status === filter)).sort(byDate);
  const selected = appointments.find((item) => item.id === detailId);
  const selectDetail = (id) => setDetail({ id, target });
  return <section aria-labelledby="lx-appointments-title">
    <div className="lx-account-head"><div><p className="lx-label">Lịch tư vấn & lái thử</p><h2 id="lx-appointments-title" className="lx-h2">Lịch hẹn của bạn</h2></div>
      <button type="button" className="lx-btn lx-btn--solid lx-btn--sm" onClick={() => onBooking('consultation')}>Đặt lịch tư vấn <ArrowRight size={14} /></button>
    </div>
    <div className="lx-tabs lx-filter-tabs" role="group" aria-label="Lọc lịch hẹn">{[['upcoming', 'Sắp tới'], ['completed', 'Hoàn thành'], ['cancelled', 'Đã hủy'], ['all', 'Tất cả']].map(([value, label]) =>
      <button type="button" key={value} aria-pressed={filter === value} onClick={() => setFilter(value)}>{label}</button>
    )}</div>
    <ul className="lx-agenda">
      {items.map((item) => <li key={item.id} className="lx-agenda-row cp-agenda-row">
        <DateMark value={item.starts_at} />
        <div className="lx-agenda-copy"><h3>{item.title}</h3><p>{formatAppointment(item.starts_at)}{item.location && ` · ${item.location}`}</p>
          {advisor && <p>Tư vấn viên · {advisor}</p>}</div>
        <span className="lx-status" data-status={item.status}>{statusLabels[item.status] || 'Đang cập nhật'}</span>
        <button type="button" className="lx-link" onClick={() => selectDetail(item.id)}>Chi tiết <ArrowRight size={14} /></button>
      </li>)}
      {!items.length && <li className="lx-state"><p>Chưa có lịch hẹn trong mục này.</p></li>}
    </ul>
    {!!requests.length && <section className="lx-requests" aria-labelledby="lx-requests-title">
      <h2 id="lx-requests-title" className="lx-h3">Yêu cầu đã gửi</h2>
      <ul className="lx-agenda">{requests.map((item) => <li className="lx-agenda-row cp-agenda-row" key={item.id}>
        <DateMark value={item.created_at} />
        <div className="lx-agenda-copy"><h3>{appointmentName(item.kind)} {item.model}</h3><p>{item.location || 'Chờ thống nhất địa điểm'} · Gửi lúc {formatAppointment(item.created_at)}</p>
          {item.preferred_day && <p>Mong muốn {preferred(item.preferred_day)}</p>}</div>
        <span className="lx-status" data-status={item.status}>{statusLabels[item.status]}</span>
        {item.can_withdraw ? <button className="lx-link lx-link--danger" type="button" onClick={() => onWithdraw(item)}>Rút yêu cầu</button> : <span />}
      </li>)}</ul>
    </section>}
    <Modal isOpen={Boolean(selected)} onClose={() => selectDetail(null)} title={selected?.title}>
      {selected && <div className="lx-dialog-copy">
        <dl className="lx-spec-list">
          <div><dt>Thời gian</dt><dd>{formatAppointment(selected.starts_at)}{selected.ends_at && ` – ${formatAppointment(selected.ends_at)}`}</dd></div>
          <div><dt>Địa điểm</dt><dd>{selected.location || 'Chưa cập nhật địa điểm'}</dd></div>
          {advisor && <div><dt>Tư vấn viên phụ trách</dt><dd>{advisor}</dd></div>}
          <div><dt>Trạng thái</dt><dd><span className="lx-status" data-status={selected.status}>{statusLabels[selected.status]}</span></dd></div>
        </dl>
        <div className="lx-actions">
          {selected.can_manage && <>
            <button className="lx-btn lx-btn--solid lx-btn--sm" type="button" onClick={() => { selectDetail(null); onEdit(selected); }}>Đổi lịch</button>
            <button className="lx-btn lx-btn--sm" type="button" onClick={() => { selectDetail(null); onCancel(selected); }}>Hủy lịch</button>
          </>}
          <button className="lx-link" type="button" onClick={() => { selectDetail(null); onChat(); }}>Nhắn tư vấn viên</button>
        </div>
      </div>}
    </Modal>
  </section>;
}

/* ---------- Profile ---------- */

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
  return <section aria-labelledby="lx-profile-title">
    <div className="lx-account-head"><div><p className="lx-label">Thông tin cá nhân</p><h2 id="lx-profile-title" className="lx-h2">Hồ sơ cá nhân</h2></div>
      <p className="lx-muted">Quản lý thông tin liên hệ và bảo mật tài khoản.</p></div>
    {notice && <p className="lx-notice" data-tone={notice.error ? 'error' : undefined} role={notice.error ? 'alert' : 'status'} style={{ marginBottom: 32 }}>{notice.text}</p>}
    <div className="lx-profile">
      <form className="lx-profile-form" onSubmit={(event) => void save(event, 'profile')}>
        <div className="lx-profile-photo">
          <PortalAvatar name={currentUser.display_name} version={profile.avatar_version} large />
          <div><strong>{currentUser.display_name}</strong><p className="lx-small lx-muted">{currentUser.username}</p>
            <div className="lx-actions">
              <label className="lx-link lx-file">Ảnh đại diện<input type="file" accept="image/jpeg,image/png,image/webp" disabled={Boolean(operation)}
                onChange={(event) => { const file = event.target.files[0]; event.target.value = ''; if (file) void updateAvatar(file); }} /></label>
              {profile.avatar_version && <button className="lx-link" type="button" disabled={Boolean(operation)} onClick={() => void updateAvatar(null)}>Xóa ảnh đại diện</button>}
            </div></div>
        </div>
        <h3 className="lx-legend">Thông tin liên hệ</h3>
        <div className="lx-form-grid">
          <label className="lx-field"><span>Họ và tên</span><input value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} autoComplete="name" /></label>
          <label className="lx-field"><span>Email</span><input type="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={120} autoComplete="email" /></label>
          <label className="lx-field"><span>Số điện thoại</span><input type="tel" inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} maxLength={20} autoComplete="tel" /></label>
          <label className="lx-field"><span>Địa chỉ</span><input value={address} onChange={(event) => setAddress(event.target.value)} maxLength={255} autoComplete="street-address" /></label>
        </div>
        <label className="lx-field"><span>Nhu cầu mua xe</span><textarea value={needs} onChange={(e) => setNeeds(e.target.value)} maxLength={500} rows={3} /></label>
        <div className="lx-actions"><button className="lx-btn lx-btn--solid" type="submit" disabled={Boolean(operation)}>{operation === 'profile' ? 'Đang lưu…' : 'Lưu thông tin'}</button></div>
      </form>
      <div className="lx-profile-side">
        <form className="lx-profile-form" onSubmit={(event) => void save(event, 'password')}>
          <h3 className="lx-legend">Bảo mật · Đổi mật khẩu</h3>
          {[['current', 'Mật khẩu hiện tại'], ['next', 'Mật khẩu mới'], ['repeat', 'Xác nhận mật khẩu mới']].map(([field, label]) =>
            <label className="lx-field" key={field}><span>{label}</span><input type="password" autoComplete={field === 'current' ? 'current-password' : 'new-password'} required
              minLength={field === 'current' ? undefined : 12} maxLength={1024} value={password[field]} onChange={(e) => setPassword({ ...password, [field]: e.target.value })} /></label>)}
          <div className="lx-actions"><button className="lx-btn" type="submit" disabled={Boolean(operation)}>{operation === 'password' ? 'Đang cập nhật…' : 'Đổi mật khẩu'}</button></div>
        </form>
        <section className="lx-profile-notifications cp-profile-notifications"><h3 className="lx-legend">Cài đặt thông báo</h3>
          <NotificationPreferences kinds={['appointment', 'chat_message', 'advisor_changed', 'showroom_changed']} /></section>
      </div>
    </div>
  </section>;
}
