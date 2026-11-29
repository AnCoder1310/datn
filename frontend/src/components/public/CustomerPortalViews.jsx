import { useState } from 'react';
import { ArrowRight, CalendarDays, CarFront, Heart, MapPin, MessageCircle, Search, ShieldCheck } from 'lucide-react';
import { VEHICLES as catalog } from '../../data/vehicleData';
import { PRICING_TARIFFS } from '../../data/feeData';
import { Modal } from '../common/Modal';
import { appointmentName, formatAppointment } from './customerPortalDates';

const VEHICLES = catalog.map((item) => item.id === 'vf5' ? { ...item, model: 'VF 5' } : item);

const statusLabels = {
  pending: 'Đã xác nhận', in_progress: 'Đang diễn ra', completed: 'Đã hoàn thành',
  cancelled: 'Đã hủy', requested: 'Chờ tư vấn viên xác nhận', processed: 'Đã tiếp nhận', waiting_assignment: 'Chờ phân công',
};
const stages = { new: 'Bắt đầu tư vấn', discovery: 'Tìm hiểu nhu cầu', qualified: 'Đang được tư vấn',
  considering: 'Đang cân nhắc', negotiating: 'Trao đổi phương án', deposit_process: 'Chuẩn bị đặt cọc',
  won: 'Đã hoàn tất tư vấn', lost: 'Đã kết thúc tư vấn' };
const specFields = [['range', 'Quãng đường'], ['power', 'Công suất'], ['battery_capacity', 'Dung lượng pin'], ['charging_dc', 'Sạc nhanh']];
const categories = { urban: 'Đi lại đô thị', midsize: 'Đi cùng gia đình', flagship: 'Trải nghiệm cao cấp', truck: 'Bán tải' };
const vehicleImage = (item) => `/vehicles/official/${item.model.toLowerCase().replaceAll(' ', '-')}.webp`;
const pricing = PRICING_TARIFFS.find((doc) => doc.category === 'Bảng giá Xe niêm yết');
const byDate = (a, b) => new Date(a.starts_at) - new Date(b.starts_at);
const upcoming = (item) => ['pending', 'in_progress'].includes(item.status) && Date.parse(item.ends_at || item.starts_at) >= Date.now();

export function PortalOverview({ name, data, onNavigate, onBooking }) {
  const favorite = data?.favorites?.[0] || data?.interested_models?.[0];
  const hero = VEHICLES.find((item) => item.model === favorite) || VEHICLES.find((item) => item.model === 'VF 7');
  const appointments = (data?.appointments || []).filter(upcoming).sort(byDate);
  const consultation = appointments.find((item) => item.kind === 'consultation');
  const drive = appointments.find((item) => item.kind === 'test_drive');
  const last = data?.conversations?.[0];
  return <>
    <section className="cp-hero">
      <div>
        <p className="cp-eyebrow">Cổng khách hàng VinFast</p>
        <h1>Xin chào, {name}</h1>
        <p>{data?.advisor_name ? 'Trao đổi với tư vấn viên, xem lịch hẹn hoặc khám phá chiếc xe tiếp theo của bạn.' : 'Tìm mẫu xe phù hợp và gửi yêu cầu để VinFast kết nối tư vấn viên cho bạn.'}</p>
        <div className="cp-actions">
          <button className="cp-primary" type="button" onClick={() => data?.advisor_name ? onNavigate('chat', last?.id) : onBooking('consultation')}><MessageCircle size={18} /> {data?.advisor_name ? 'Nhắn tư vấn viên' : 'Yêu cầu tư vấn'}</button>
          <button className="cp-secondary" type="button" onClick={() => onNavigate('vehicles')}>Khám phá xe <ArrowRight size={17} /></button>
        </div>
      </div>
      {hero && <img src={vehicleImage(hero)} alt={hero.name} />}
    </section>
    <div className="cp-overview-grid">
      <section className="cp-panel cp-contact">
        <div className="cp-section-title"><MessageCircle size={19} /><h2>Tư vấn viên của bạn</h2></div>
        <strong>{data?.advisor_name || 'Đang chờ phân công'}</strong>
        {data?.showroom && <span className="cp-meta"><MapPin size={15} /> {data.showroom}</span>}
        <span className="cp-status" data-status={data?.assignment_pending ? 'waiting_assignment' : undefined}>
          {data?.assignment_pending ? (data.advisor_name ? 'Đang chờ bàn giao' : 'Đang chờ phân công')
            : stages[data?.stage] || (data?.advisor_name ? 'Đã có tư vấn viên' : 'Chưa kết nối tư vấn viên')}
        </span>
        {last?.preview && <button className="cp-thread-preview" type="button" onClick={() => onNavigate('chat', last.id)}><span>Hội thoại gần nhất</span><strong>{last.preview}</strong></button>}
      </section>
      <section className="cp-panel cp-contact">
        <div className="cp-section-title"><CalendarDays size={19} /><h2>Lịch tiếp theo</h2></div>
        {[['Tư vấn', consultation, 'consultation'], ['Lái thử', drive, 'test_drive']].map(([label, item, kind]) =>
          <div className="cp-overview-row" key={kind}>
            <div><strong>{label}</strong><p>{item ? formatAppointment(item.starts_at) : 'Chưa có lịch sắp tới'}</p></div>
            <button className="cp-link" type="button" onClick={() => item ? onNavigate('appointments') : onBooking(kind)}>
              {item ? 'Xem lịch' : kind === 'test_drive' ? 'Đăng ký lái thử' : 'Đặt lịch tư vấn'}
            </button>
          </div>
        )}
      </section>
      <section className="cp-panel cp-contact">
        <div className="cp-section-title"><Heart size={19} /><h2>Xe đang quan tâm</h2></div>
        <p>{[...new Set([...(data?.favorites || []), ...(data?.interested_models || [])])].join(' · ') || 'Khám phá các dòng xe và lưu mẫu bạn muốn xem lại.'}</p>
        <button className="cp-link" type="button" onClick={() => onNavigate(data?.favorites?.length ? 'favorites' : 'vehicles')}>{data?.favorites?.length ? 'Xem xe đã lưu' : 'Xem danh mục xe'} <ArrowRight size={16} /></button>
      </section>
    </div>
  </>;
}

function Specs({ vehicle }) {
  return <dl className="cp-specs">{specFields.map(([key, label]) => <div key={key}>
    <dt>{label}</dt><dd>{vehicle.specs?.[key] || vehicle[key] || (key === 'charging_dc' ? vehicle.charging_time : null) || 'Đang cập nhật'}</dd>
  </div>)}</dl>;
}

export function PortalVehicles({ savedOnly, favorites, onFavorite, onBooking, onExplore }) {
  const [query, setQuery] = useState('');
  const [segment, setSegment] = useState('');
  const [needs, setNeeds] = useState('');
  const [detail, setDetail] = useState(null);
  const [selected, setSelected] = useState([]);
  const [compare, setCompare] = useState(false);
  const find = query.trim().toLocaleLowerCase('vi');
  const list = VEHICLES.filter((item) => (!savedOnly || favorites.includes(item.model))
    && (!segment || item.segment === segment) && (!needs || item.category === needs)
    && (!find || `${item.model} ${item.name} ${item.segment}`.toLocaleLowerCase('vi').includes(find)));
  const segments = [...new Set(VEHICLES.map((item) => item.segment))];

  return <section>
    <div className="cp-page-title"><h1>{savedOnly ? 'Xe quan tâm' : 'Khám phá xe VinFast'}</h1>
      <p>{savedOnly ? 'Xem lại các mẫu xe bạn đã lưu.' : 'Tìm dòng xe phù hợp với nhu cầu của bạn.'}</p></div>
    {!savedOnly && <div className="cp-filters">
      <label className="cp-search"><Search size={18} /><input aria-label="Tìm dòng xe" placeholder="Tìm theo tên hoặc dòng xe" value={query} onChange={(e) => setQuery(e.target.value)} /></label>
      <select aria-label="Phân khúc" value={segment} onChange={(e) => setSegment(e.target.value)}><option value="">Mọi phân khúc</option>{segments.map((value) => <option key={value}>{value}</option>)}</select>
      <select aria-label="Nhu cầu sử dụng" value={needs} onChange={(e) => setNeeds(e.target.value)}><option value="">Mọi nhu cầu sử dụng</option>{Object.entries(categories).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select>
      <button className="cp-secondary" type="button" disabled={selected.length < 2} onClick={() => setCompare(true)}>So sánh ({selected.length}/3)</button>
    </div>}
    {list.length ? <div className="cp-vehicle-grid">{list.map((item) => {
      const saved = favorites.includes(item.model);
      return <article className="cp-panel cp-vehicle" key={item.id}>
        <div className="cp-vehicle-image"><img src={vehicleImage(item)} alt={item.name} loading="lazy" />
          <button className="cp-save" type="button" aria-pressed={saved} aria-label={`${saved ? 'Bỏ lưu' : 'Lưu'} ${item.model}`} onClick={() => onFavorite(item.model, !saved)}><Heart size={19} fill={saved ? 'currentColor' : 'none'} /></button>
        </div>
        <div className="cp-vehicle-copy"><span className="cp-eyebrow">{item.segment}</span><h2>{item.name}</h2>
          <p>{item.tagline}</p>
          <div className="cp-actions">
            <button className="cp-secondary" type="button" onClick={() => setDetail(item)}>Xem chi tiết</button>
            {savedOnly ? <button className="cp-link" type="button" onClick={() => onBooking('consultation', item.model)}>Đặt lịch tư vấn</button>
              : <label className="cp-check"><input type="checkbox" checked={selected.includes(item.model)}
                disabled={selected.length === 3 && !selected.includes(item.model)}
                onChange={(e) => setSelected((old) => e.target.checked ? [...old, item.model] : old.filter((model) => model !== item.model))} /> So sánh</label>}
          </div>
        </div>
      </article>;
    })}</div> : <div className="cp-panel cp-empty"><CarFront size={28} /><p>{savedOnly ? 'Bạn chưa lưu mẫu xe nào.' : 'Chưa tìm thấy dòng xe phù hợp.'}</p>
      {savedOnly && <button className="cp-primary" type="button" onClick={onExplore}>Khám phá xe</button>}
    </div>}
    <Modal isOpen={Boolean(detail)} onClose={() => setDetail(null)} title={detail?.name}>
      {detail && <div className="cp-details">
        <img src={vehicleImage(detail)} alt={detail.name} />
        <p>{detail.description}</p><Specs vehicle={detail} />
        <button className="cp-secondary" type="button" aria-pressed={favorites.includes(detail.model)} onClick={() => onFavorite(detail.model, !favorites.includes(detail.model))}>
          <Heart size={17} /> {favorites.includes(detail.model) ? 'Bỏ lưu xe' : 'Quan tâm đến xe'}
        </button>
        {detail.highlights?.length > 0 && <ul>{detail.highlights.map((item) => <li key={item}>{item}</li>)}</ul>}
        {!!pricing?.file_url && <a href={pricing.file_url} target="_blank" rel="noreferrer">Xem bảng giá VinFast · {pricing.effective_date}</a>}
        <div className="cp-actions">
          <button className="cp-primary" type="button" onClick={() => { setDetail(null); onBooking('test_drive', detail.model); }}>Đăng ký lái thử</button>
          <button className="cp-secondary" type="button" onClick={() => { setDetail(null); onBooking('consultation', detail.model); }}>Đặt lịch tư vấn</button>
        </div>
      </div>}
    </Modal>
    <Modal isOpen={compare} onClose={() => setCompare(false)} title="So sánh dòng xe" maxWidth={920}>
      <div className="cp-compare">{VEHICLES.filter((item) => selected.includes(item.model)).map((item) =>
        <article key={item.model}><h3>{item.name}</h3><p>{item.segment}</p><Specs vehicle={item} /></article>
      )}</div>
    </Modal>
  </section>;
}

export function PortalAppointments({ appointments, requests, advisor, target, onEdit, onCancel, onChat, onBooking }) {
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
        <div><h2>{item.title}</h2><p>{formatAppointment(item.starts_at)}{item.location && ` · ${item.location}`}</p></div>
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
        await onSave(name.trim(), { email: email.trim() || null, phone: phone.replace(/\s+/g, '') || null, purchase_needs: needs.trim() || null });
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
  </section>;
}
