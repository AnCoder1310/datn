import Image from 'next/image';
import { useEffect, useRef, useState } from 'react';
import {
  ArrowDown, ArrowLeft, ArrowRight, ArrowUpRight, CalendarDays, ChevronDown, ChevronRight, Heart,
  LogOut, MapPin, Menu, MessageCircle, Phone, Search, ShieldCheck, X,
} from 'lucide-react';
import { salesCopilotApi } from '../../api/salesCopilotApi';
import { useLoad } from '../../hooks/useLoad';
import { SaveVehicle } from './CustomerVehicleCatalog';
import { CustomerBooking } from './CustomerBooking';
import { PortalAvatar } from './CustomerPortalViews';
import { formatAppointment } from './customerPortalDates';
import './customerHome.css';

const navSections = [['#dong-xe', 'Khám phá xe'], ['#cong-nghe', 'Công nghệ'], ['#showroom', 'Showroom']];
const accountPages = [['vehicles', 'Danh mục và so sánh'], ['favorites', 'Xe quan tâm'], ['appointments', 'Lịch hẹn'], ['profile', 'Hồ sơ cá nhân']];
const priceBands = [
  ['low', 'Dưới 500 triệu', 0, 500_000_000],
  ['mid', '500 triệu – dưới 1 tỷ', 500_000_000, 1_000_000_000],
  ['high', 'Từ 1 tỷ', 1_000_000_000, Infinity],
];
const formatPrice = new Intl.NumberFormat('vi-VN', { style: 'currency', currency: 'VND' });
const formatNumber = new Intl.NumberFormat('vi-VN');
const emptyFilters = { segment: '', price: '', usage: '', seats: '' };
const normalizeSearch = (value) => value.toLowerCase().normalize('NFD').replace(/\p{Diacritic}|\s/gu, '').replaceAll('đ', 'd');
const slides = [
  { label: 'VF 9', heading: ['Tương lai', 'chuyển động.'], description: 'Trải nghiệm di chuyển theo cách của bạn.',
    photo: '/vehicles/official/vf-9.webp', fallback: '/vehicles/user/vf9.jpg', alt: 'VinFast VF 9', model: 'VF 9' },
  { label: 'VF 6', heading: ['Mỗi ngày,', 'một hành trình.'], description: 'Khám phá mẫu SUV điện dành cho gia đình.',
    photo: '/vehicles/official/vf-6-green.webp', fallback: '/vehicles/user/vf6-city.jpg', alt: 'VinFast VF 6', model: 'VF 6' },
  { label: 'Dòng xe VinFast', heading: ['Chọn xe.', 'Chọn cách đi.'], description: 'Tìm mẫu xe phù hợp với nhu cầu của bạn.',
    photo: '/vehicles/user/vf-lineup.jpg', fallback: '/vehicles/user/vf9.jpg', alt: 'Dàn xe điện VinFast' },
];
const carImage = (model) => `/vehicles/official/${model.toLowerCase().replaceAll(' ', '-')}.webp`;

function HomeImage({ src, fallback, alt, sizes, priority = false, loading, className, ...props }) {
  const [failed, setFailed] = useState(0);
  return failed > (fallback ? 1 : 0)
    ? <div className="vh-image-unavailable" role={alt ? 'img' : undefined} aria-label={alt || undefined} />
    : <Image src={failed ? fallback : src} alt={alt} fill sizes={sizes} preload={priority && !failed}
      loading={priority && failed ? 'eager' : loading}
      className={className} onError={() => setFailed((current) => current + 1)} {...props} />;
}

function Brand({ onClick }) {
  return <a className="vh-brand" href="#trang-chu" aria-label="Trang chủ VinFast" onClick={onClick}>
    <Image src="/vinfast-official-logo.png" alt="" width={39} height={36} /> <span>VINFAST</span>
  </a>;
}

export function CustomerPortalHeader({ tab, onNavigate, onSection, onLogout, notificationButton, unread, vehicles, onDetail, name, avatarVersion }) {
  const [open, setOpen] = useState('');
  const [panel, setPanel] = useState('');
  const [query, setQuery] = useState('');
  const dialog = useRef(null);
  const header = useRef(null);
  const search = useRef(null);
  const title = open === 'search' ? 'Tìm mẫu xe' : 'Tài khoản và điều hướng';
  const needle = normalizeSearch(query.trim());
  const results = vehicles.filter((vehicle) => normalizeSearch(`${vehicle.name} ${vehicle.segment}`).includes(needle));
  function openMenu(mode) {
    setPanel('');
    setOpen(mode);
    dialog.current?.showModal();
  }
  useEffect(() => {
    if (open === 'search') search.current?.focus();
  }, [open]);
  useEffect(() => {
    if (!panel) return;
    const closeOutside = (event) => { if (!header.current?.contains(event.target)) setPanel(''); };
    const closeOnEscape = (event) => {
      if (event.key !== 'Escape') return;
      header.current?.querySelector('[aria-expanded="true"][aria-controls="vh-mega"]')?.focus();
      setPanel('');
    };
    document.addEventListener('pointerdown', closeOutside);
    document.addEventListener('keydown', closeOnEscape);
    return () => {
      document.removeEventListener('pointerdown', closeOutside);
      document.removeEventListener('keydown', closeOnEscape);
    };
  }, [panel]);

  function viewVehicle(vehicle) {
    dialog.current?.close();
    setPanel('');
    onDetail(vehicle);
  }

  function openSection(event) {
    setPanel('');
    dialog.current?.close();
    if (tab === 'overview' || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    onSection(event.currentTarget.hash.slice(1));
  }

  return <>
    <header ref={header} className="vh-header" data-menu={panel ? 'open' : undefined} data-interior={tab !== 'overview' || undefined}>
      <Brand onClick={openSection} />
      <nav className="vh-desktop-nav" aria-label="Tìm hiểu VinFast">
        {[['models', 'Khám phá xe'], ['experience', 'Trải nghiệm']].map(([key, label]) =>
          <button key={key} type="button" aria-expanded={panel === key} aria-controls="vh-mega"
            onClick={() => setPanel(panel === key ? '' : key)}>{label} <ChevronDown size={14} /></button>)}
        <a href="#showroom" onClick={openSection}>Showroom</a>
        <button type="button" aria-current={tab === 'chat' ? 'page' : undefined} onClick={() => {
          setPanel('');
          onNavigate('chat');
        }}>Tư vấn{unread > 0 && <span className="vh-unread">{unread}</span>}</button>
      </nav>
      <div className="vh-header-actions">
        <button type="button" className="vh-menu-toggle" aria-haspopup="dialog" aria-controls="vh-menu"
          aria-label="Tìm mẫu xe" onClick={() => openMenu('search')}><Search size={21} /></button>
        <button type="button" className="vh-menu-toggle" aria-label="Xe đã lưu" onClick={() => { setPanel(''); onNavigate('favorites'); }}><Heart size={20} /></button>
        {notificationButton}
        <a className="vh-header-book" href="#lai-thu" onClick={openSection}>Đặt lịch lái thử <ArrowUpRight size={16} /></a>
        <button type="button" className="vh-menu-toggle" aria-haspopup="dialog" aria-controls="vh-menu" aria-expanded={open === 'account'}
          aria-label="Mở menu và tài khoản" onClick={() => openMenu('account')}>
          <span className="vh-account-icon"><PortalAvatar name={name} version={avatarVersion} /></span><Menu className="vh-mobile-icon" size={24} />
        </button>
      </div>
      {panel && <div className="vh-mega" id="vh-mega">
        <div className="vh-wrap vh-mega-inner">
          <div><p className="vh-label">VinFast</p><h2>{panel === 'models' ? 'Dòng xe điện' : 'Trải nghiệm VinFast'}</h2></div>
          {panel === 'models'
            ? <div className="vh-mega-models">{vehicles.map((vehicle) =>
              <button key={vehicle.model} type="button" onClick={() => viewVehicle(vehicle)}>
                <strong>{vehicle.name}</strong><span>{vehicle.segment}</span><ArrowUpRight size={17} />
              </button>)}</div>
            : <div className="vh-mega-models">
              {[['#cong-nghe', 'Công nghệ và sạc'], ['#lai-thu', 'Đặt lịch lái thử'], ['#showroom', 'Tìm showroom']].map(([href, label]) =>
                <a key={href} href={href} onClick={openSection}><strong>{label}</strong><ArrowUpRight size={17} /></a>)}
            </div>}
          <a className="vh-text-button" href={panel === 'models' ? '#dong-xe' : '#cong-nghe'} onClick={openSection}>
            {panel === 'models' ? 'Xem tất cả dòng xe' : 'Khám phá công nghệ'} <ArrowRight size={17} />
          </a>
        </div>
      </div>}
    </header>
    <dialog id="vh-menu" className="vh-menu" ref={dialog} aria-label={title} onClose={() => { setOpen(''); setQuery(''); }}>
      <div className="vh-menu-top"><Brand onClick={openSection} /><button type="button" aria-label="Đóng menu" onClick={() => dialog.current?.close()}><X size={25} /></button></div>
      {open === 'search' ? <div className="vh-search">
        <label htmlFor="vh-search-input">Tìm mẫu xe</label>
        <input id="vh-search-input" ref={search} type="search" value={query} placeholder="Tên xe hoặc phân khúc" onChange={(event) => setQuery(event.target.value)} />
        <ul>{results.map((vehicle) => <li key={vehicle.model}>
          <button type="button" onClick={() => viewVehicle(vehicle)}>{vehicle.name}<ArrowUpRight size={17} /></button>
        </li>)}</ul>
        {!results.length && <p role="status">{vehicles.length ? 'Chưa có mẫu xe phù hợp.' : 'Danh mục xe chưa sẵn sàng.'}</p>}
      </div> : <><nav aria-label="Cổng khách hàng">
        <a href="#trang-chu" onClick={openSection}>Trang chủ <ChevronRight size={21} /></a>
        {navSections.map(([href, label]) => <a key={href} href={href} onClick={openSection}>{label} <ChevronRight size={21} /></a>)}
        <a href="#lai-thu" onClick={openSection}>Đặt lịch lái thử <ChevronRight size={21} /></a>
        {[['chat', 'Hội thoại'], ...accountPages].map(([page, label]) => <button type="button" key={page}
          aria-current={tab === page ? 'page' : undefined}
          onClick={() => { dialog.current?.close(); onNavigate(page); }}>{label} <ChevronRight size={21} /></button>)}
      </nav>
      <button type="button" className="vh-menu-logout" onClick={() => { dialog.current?.close(); onLogout(); }}><LogOut size={18} /> Đăng xuất</button></>}
    </dialog>
  </>;
}

function HomeHero({ onDrive }) {
  const [index, setIndex] = useState(0);
  const slide = slides[index];
  const change = (step) => setIndex((value) => (value + step + slides.length) % slides.length);
  return <section className="vh-hero" data-scene={index} aria-label="Xe điện nổi bật">
    <div className="vh-hero-media" key={slide.photo}>
      <span className="vh-studio-wordmark" aria-hidden="true">{slide.label}</span>
      <HomeImage src={slide.photo} fallback={slide.fallback} alt={slide.alt} sizes="100vw" priority={index === 0} loading={index ? 'eager' : undefined} />
    </div>
    <div className="vh-wrap vh-hero-inner">
      <div className="vh-hero-copy" key={slide.label}>
        <p className="vh-label"><span className="vh-hero-line" /> VinFast / {slide.label}</p>
        <h1>{slide.heading[0]}<br />{' '}{slide.heading[1]}</h1>
        <p>{slide.description}</p>
        <div className="vh-hero-actions">
          <a className="vh-button vh-button-primary" href="#dong-xe">Khám phá dòng xe <ArrowUpRight size={20} /></a>
          <a className="vh-button vh-button-outline" href="#lai-thu" onClick={slide.model && index > 0 ? (event) => {
            event.preventDefault();
            onDrive(slide.model);
          } : undefined}>Đặt lịch lái thử <ArrowRight size={20} /></a>
        </div>
      </div>
      <div className="vh-hero-bottom">
        <a className="vh-scroll" href="#dong-xe"><ArrowDown size={18} /><span>Cuộn để khám phá</span></a>
        <div className="vh-hero-controls">
          <button type="button" aria-label="Ảnh trước" onClick={() => change(-1)}><ArrowLeft size={19} /></button>
          <span aria-live="polite"><span className="vh-hero-counter">{index + 1} / {slides.length}</span><strong>{slide.label}</strong></span>
          <button type="button" aria-label="Ảnh tiếp theo" onClick={() => change(1)}><ArrowRight size={19} /></button>
        </div>
      </div>
    </div>
  </section>;
}

function VehicleFacts({ vehicle }) {
  return <dl className="vh-facts">
    <div><dt>Số chỗ</dt><dd>{vehicle.seats}</dd></div>
    {vehicle.range_km != null && <div><dt>Quãng đường tối đa</dt><dd>{formatNumber.format(vehicle.range_km)} km</dd></div>}
  </dl>;
}

function VehicleTile({ vehicle, onDetail, onConsult, onFavorite, saved }) {
  const price = vehicle.list_price_vnd;
  return <article className="vh-car">
    <div className="vh-car-stage"><button className="vh-car-image" type="button" onClick={() => onDetail(vehicle)} aria-label={`Xem chi tiết ${vehicle.name}`}>
      <HomeImage src={carImage(vehicle.model)} alt="" sizes="(max-width: 650px) 90vw, 46vw" />
      <span className="vh-car-arrow" aria-hidden="true"><ArrowUpRight size={23} /></span>
    </button>
    <SaveVehicle model={vehicle.model} saved={saved} onFavorite={onFavorite} />
    </div>
    <div className="vh-car-info">
      <span className="vh-label">{vehicle.segment}</span>
      <h3>{vehicle.name}</h3>
      <VehicleFacts vehicle={vehicle} />
      <p className="vh-price">{price == null ? 'Giá đang cập nhật' : <>Giá tham khảo từ <strong>{formatPrice.format(price)}</strong></>}</p>
      <div className="vh-car-actions">
        <button type="button" onClick={() => onDetail(vehicle)}>Xem chi tiết <ArrowUpRight size={16} /></button>
        <button type="button" onClick={() => onConsult(vehicle.model)}>Đăng ký tư vấn <ArrowRight size={16} /></button>
      </div>
    </div>
  </article>;
}

function VehicleFinder({ catalog, onDetail, onConsult, onCompare, favorites, onFavorite }) {
  const [filters, setFilters] = useState(emptyFilters);
  const vehicles = (catalog.data || []).filter((vehicle) => vehicle.model !== "VF Wild");
  const band = priceBands.find(([id]) => id === filters.price);
  const matches = vehicles.filter((v) => (!filters.segment || filters.segment === v.segment)
    && (!filters.usage || filters.usage === v.usage) && (!filters.seats || Number(filters.seats) === v.seats)
    && (!band || (v.list_price_vnd != null && v.list_price_vnd >= band[2] && v.list_price_vnd < band[3])));
  const fields = [
    ['segment', 'Phân khúc', [...new Set(vehicles.map((v) => v.segment))].map((v) => [v, v])],
    ['price', 'Mức giá', priceBands.map(([id, label]) => [id, label])],
    ['usage', 'Nhu cầu sử dụng', [...new Set(vehicles.map((v) => v.usage))].map((v) => [v, v])],
    ['seats', 'Số chỗ ngồi', [...new Set(vehicles.map((v) => v.seats))].sort((a, b) => a - b).map((v) => [v, `${v} chỗ`])],
  ];
  return <section id="dong-xe" className="vh-section vh-lineup">
    <div className="vh-wrap">
      <div className="vh-section-head">
        <div><p className="vh-label">Dòng xe VinFast</p><h2>Tìm chiếc xe<br />dành cho bạn.</h2></div>
        <button type="button" className="vh-text-button" onClick={onCompare}>So sánh và lưu xe <ArrowUpRight size={18} /></button>
      </div>
      {catalog.isRefreshing && !catalog.data && <p className="vh-state" role="status">Đang tải danh mục xe…</p>}
      {catalog.error && <p className="vh-state" role="alert">{catalog.error} <button type="button" onClick={catalog.reload}>Thử lại</button></p>}
      {vehicles.length > 0 && <>
        <div className="vh-filters" aria-label="Tìm xe phù hợp">
          {fields.map(([key, label, options]) => <label key={key}>{label}
            <select value={filters[key]} onChange={(e) => setFilters({ ...filters, [key]: e.target.value })}>
              <option value="">Tất cả</option>
              {options.map(([value, title]) => <option key={value} value={value}>{title}</option>)}
            </select>
          </label>)}
        </div>
        <div className="vh-results"><p role="status">{matches.length} mẫu xe</p>
          {Object.values(filters).some(Boolean) && <button type="button" onClick={() => setFilters(emptyFilters)}>Xóa bộ lọc</button>}
        </div>
        {matches.length ? <div className="vh-car-grid">{matches.map((vehicle) =>
          <VehicleTile key={vehicle.model} vehicle={vehicle} onDetail={onDetail} onConsult={onConsult}
            saved={favorites.includes(vehicle.model)} onFavorite={onFavorite} />
        )}</div> : <p className="vh-state">Chưa có mẫu xe phù hợp với bộ lọc.</p>}
      </>}
      {catalog.status === 'ready' && !vehicles.length && <p className="vh-state">Chưa có dòng xe trong danh mục.</p>}
    </div>
  </section>;
}

const experiences = [
  ['Công nghệ xe điện', 'Tìm hiểu vận hành, pin và các trang bị theo từng phiên bản.', '#dong-xe'],
  ['Pin và hệ thống sạc', 'Tìm điểm sạc và xem hướng dẫn sử dụng của V-Green.', 'https://vgreen.net/vi/tram-sac-o-to'],
  ['An toàn và hỗ trợ lái', 'Xem tính năng an toàn của mẫu xe bạn quan tâm.', '#dong-xe'],
  ['Không gian nội thất', 'Tìm mẫu xe theo số chỗ và nhu cầu đi lại.', '#dong-xe'],
  ['Chính sách bảo hành', 'Đối chiếu thời hạn và điều kiện bảo hành tại VinFast.', 'https://vinfastauto.com/vn_vi/chinh-sach-bao-hanh-oto'],
];

function Experience() {
  const [active, setActive] = useState(0);
  const [, description, href] = experiences[active];
  return <section id="cong-nghe" className="vh-section vh-experience">
    <div className="vh-wrap vh-experience-grid">
      <div className="vh-experience-photo"><HomeImage src="/vehicles/user/vf8-night.jpeg" fallback="/vehicles/official/vf-8.webp" alt="VinFast VF 8 trong không gian đô thị về đêm" sizes="(max-width: 800px) 100vw, 55vw" /></div>
      <div className="vh-experience-copy">
        <div><p className="vh-label">Trải nghiệm VinFast</p><h2>Hiểu chiếc xe.<br />Tận hưởng hành trình.</h2></div>
        <div className="vh-experience-list">
          {experiences.map(([label], index) => <div key={label}>
            <button type="button" aria-expanded={index === active} aria-controls={`vh-experience-${index}`} onClick={() => setActive(index)}>
              {label} <span aria-hidden="true">{index === active ? '−' : '+'}</span>
            </button>
            <div id={`vh-experience-${index}`} hidden={index !== active}>
              {index === active && <><p>{description}</p><a href={href}>Tìm hiểu thêm <ArrowUpRight size={15} /></a></>}
            </div>
          </div>)}
        </div>
      </div>
    </div>
  </section>;
}

function ShowroomSection({ onConsult }) {
  const rooms = useLoad(() => salesCopilotApi.getPublicShowrooms());
  const [query, setQuery] = useState('');
  const matches = (rooms.data || []).filter((room) =>
    normalizeSearch([room.name, room.address, room.city].filter(Boolean).join(' ')).includes(normalizeSearch(query)));
  return <section id="showroom" className="vh-section vh-showrooms">
    <div className="vh-wrap">
      <div className="vh-section-head"><div><p className="vh-label">Showroom VinFast</p><h2>Gặp chúng tôi.</h2></div></div>
      <figure className="vh-showroom-photo">
        <div><HomeImage src="/vehicles/user/vf6-lineup.webp" alt="Dàn xe VinFast tại khu trưng bày" sizes="(max-width: 950px) 95vw, 1450px" /></div>
        <figcaption>Ảnh minh họa dàn xe VinFast</figcaption>
      </figure>
      {rooms.isRefreshing && !rooms.data && <p className="vh-state" role="status">Đang tải showroom…</p>}
      {rooms.error && <p className="vh-state" role="alert">{rooms.error} <button type="button" onClick={rooms.reload}>Thử lại</button></p>}
      {rooms.status === 'ready' && !rooms.data?.length && <p className="vh-state">Chưa có showroom đang hoạt động.</p>}
      {!!rooms.data?.length && <label className="cp-search vh-showroom-search"><Search size={18} />
        <input aria-label="Tìm showroom theo khu vực" placeholder="Tên showroom, thành phố hoặc tỉnh" value={query} onChange={(event) => setQuery(event.target.value)} />
      </label>}
      {!!rooms.data?.length && !matches.length && <p className="vh-state" role="status">Chưa có showroom phù hợp với khu vực này.</p>}
      {!!matches.length && <div className="vh-room-grid">{matches.map((room) => {
        const address = [...new Set([room.address, room.city].filter(Boolean))].join(', ');
        return <article key={room.id} className="vh-room">
          <div className="vh-room-icon" aria-hidden="true"><MapPin size={26} /></div>
          <h3>{room.name}</h3>
          <p>{address || 'Chưa cập nhật địa chỉ'}</p>
          {room.phone && <a className="vh-room-phone" href={`tel:${room.phone.replace(/[^+\d]/g, '')}`}><Phone size={15} />{room.phone}</a>}
          <div className="vh-room-actions">
            {address && <a href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${room.name}, ${address}`)}`} target="_blank" rel="noreferrer">Xem bản đồ <ArrowUpRight size={17} /></a>}
            <button type="button" onClick={() => onConsult(room.id)}>Đăng ký tư vấn <ArrowRight size={17} /></button>
          </div>
        </article>;
      })}</div>}
    </div>
  </section>;
}

export function CustomerHome({ currentUser, data, catalog, onNavigate, onBooking, onBookingDone, onDetail, requestedModel, onFavorite }) {
  const [drive, setDrive] = useState({ kind: 'test_drive', model: requestedModel });
  const [openedAt] = useState(Date.now);
  const upcoming = (data?.appointments || []).filter((item) =>
    ['pending', 'in_progress'].includes(item.status) && Date.parse(item.ends_at || item.starts_at) >= openedAt)
    .sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at))[0];

  useEffect(() => {
    const header = document.querySelector('.vh-header');
    const marker = document.querySelector('.vh-hero-end');
    const root = document.querySelector('.vh-home');
    if (!root || !header || !marker || !('IntersectionObserver' in window)) return;
    const sticky = new IntersectionObserver(([entry]) => {
      header.toggleAttribute('data-solid', entry.boundingClientRect.top < header.offsetHeight);
    }, { rootMargin: '-75px 0px 0px 0px' });
    sticky.observe(marker);
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return () => { sticky.disconnect(); header.removeAttribute('data-solid'); };
    const reveal = new IntersectionObserver((entries) => {
      entries.forEach(({ target, isIntersecting }) => {
        if (!isIntersecting) return;
        target.classList.add('vh-revealed');
        reveal.unobserve(target);
      });
    }, { threshold: 0.08 });
    root.querySelectorAll('.vh-section').forEach((section) => reveal.observe(section));
    return () => { sticky.disconnect(); reveal.disconnect(); header.removeAttribute('data-solid'); };
  }, []);

  function selectDrive(model) {
    setDrive((previous) => ({ kind: 'test_drive', model, key: (previous.key || 0) + 1 }));
    window.requestAnimationFrame(() => document.getElementById('lai-thu')?.scrollIntoView({ block: 'start' }));
  }

  return <div className="vh-home" id="trang-chu">
    <main id="vh-content">
      <HomeHero onDrive={selectDrive} />
      <div className="vh-hero-end" aria-hidden="true" />
      <VehicleFinder catalog={catalog} onDetail={onDetail} favorites={data?.favorites || []} onFavorite={onFavorite} onConsult={(model) => onBooking('consultation', model)}
        onCompare={() => onNavigate('vehicles')} />
      <Experience />
      <section id="lai-thu" className="vh-section vh-booking">
        <div className="vh-wrap vh-booking-grid">
          <div className="vh-booking-intro">
            <p className="vh-label"><CalendarDays size={16} /> Lái thử VinFast</p>
            <h2>Cầm lái.<br />Tự cảm nhận.</h2>
            <p>Chọn dòng xe và showroom để xem khung giờ phù hợp.</p>
            <div className="vh-booking-photo"><HomeImage src="/vehicles/user/vf6-city.jpg" fallback="/vehicles/official/vf-6.webp" alt="VinFast VF 6 màu xanh" sizes="(max-width: 800px) 95vw, 40vw" /></div>
          </div>
          <CustomerBooking key={drive.key} initial={drive} currentUser={currentUser} profile={data?.profile}
            embedded models={catalog.data?.map(({ model }) => model)}
            onDone={onBookingDone} onChat={(id) => onNavigate('chat', id)} onAppointments={() => onNavigate('appointments')} />
        </div>
      </section>
      <ShowroomSection onConsult={(room) => onBooking('consultation', null, null, room)} />
    </main>
    <footer className="vh-footer">
      <div className="vh-wrap">
        <div className="vh-footer-main">
          <Brand />
          <nav aria-label="Liên kết cuối trang">
            <a href="#dong-xe">Dòng xe</a><a href="#cong-nghe">Khám phá</a><a href="#lai-thu">Đặt lịch</a><a href="#showroom">Liên hệ</a>
          </nav>
          <button className="vh-text-button" type="button" onClick={() => data?.advisor_name ? onNavigate('chat') : onBooking('consultation')}>
            <MessageCircle size={19} /> {data?.advisor_name ? `Nhắn ${data.advisor_name}` : 'Kết nối tư vấn viên'}
          </button>
        </div>
        {(upcoming || data?.assignment_pending || !!data?.favorites?.length) && <div className="vh-customer-links">
          {upcoming && <button className="vh-text-button" type="button" onClick={() => onNavigate('appointments')}><CalendarDays size={17} /> Lịch tiếp theo · {formatAppointment(upcoming.starts_at)}</button>}
          {data?.assignment_pending && <p>{data.advisor_name ? 'Yêu cầu đang chờ bàn giao' : 'Đang chờ phân công tư vấn viên'}</p>}
          {!!data?.favorites?.length && <button className="vh-text-button" type="button" onClick={() => onNavigate('favorites')}><Heart size={17} /> Xe đã lưu ({data.favorites.length})</button>}
        </div>}
        <div className="vh-footer-legal">
          <a href="https://vinfastauto.com/vn_vi/dieu-khoan-phap-ly">Điều khoản sử dụng</a>
          <a href="https://vinfastauto.com/vn_vi/privacy-policy">Chính sách bảo mật</a>
          <a href="https://vinfastauto.com/vn_vi/chinh-sach-bao-hanh-oto"><ShieldCheck size={16} /> Bảo hành</a>
        </div>
      </div>
    </footer>
  </div>;
}
