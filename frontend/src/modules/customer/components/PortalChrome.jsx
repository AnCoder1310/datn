import Image from 'next/image';
import { useEffect, useRef, useState } from 'react';
import { ArrowRight, ArrowUpRight, ChevronDown, LogOut, Menu, Search, X } from 'lucide-react';
import '@fontsource/be-vietnam-pro/300.css';
import '@fontsource/be-vietnam-pro/800.css';
import { cutoutImage, searchKey, TAGLINES, WARRANTY_URL } from './portalContent';
import './luxe.css';

/* ---------- Media ---------- */

export function LuxImage({ src, fallback, alt = '', sizes = '100vw', preload = false, fit, className }) {
  const [failed, setFailed] = useState(0);
  const current = failed === 0 ? src : failed === 1 && fallback ? fallback : null;
  if (!current) return <div className="lx-media-missing" role={alt ? 'img' : undefined} aria-label={alt || undefined}>VinFast</div>;
  return <Image key={current} src={current} alt={alt} fill sizes={sizes} preload={preload && failed === 0}
    loading={preload ? 'eager' : undefined} className={className} style={fit ? { objectFit: fit } : undefined}
    onError={() => setFailed((value) => value + 1)} />;
}

export function ModelStage({ model, light = false, word = true, sizes, preload, className = '', children }) {
  return <div className={`lx-stage${light ? ' lx-stage--light' : ''} ${className}`}>
    {word && <span className="lx-stage-word" aria-hidden="true">{model}</span>}
    <LuxImage src={cutoutImage(model)} alt="" sizes={sizes || '(max-width: 900px) 100vw, 60vw'} preload={preload} />
    {children}
  </div>;
}

/* ---------- Motion ---------- */

/** Adds `.is-in` to every `.lx-reveal` under `root` once it scrolls into view, including nodes rendered later. */
export function useReveal(root) {
  useEffect(() => {
    const node = root.current;
    if (!node) return undefined;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduce || !('IntersectionObserver' in window)) {
      const showAll = () => node.querySelectorAll('.lx-reveal').forEach((item) => item.classList.add('is-in'));
      showAll();
      const mutations = new MutationObserver(showAll);
      mutations.observe(node, { childList: true, subtree: true });
      return () => mutations.disconnect();
    }
    const seen = new WeakSet();
    const reveal = new IntersectionObserver((entries) => entries.forEach(({ target, isIntersecting }) => {
      if (!isIntersecting) return;
      target.classList.add('is-in');
      reveal.unobserve(target);
    }), { threshold: 0.12, rootMargin: '0px 0px -6% 0px' });
    const scan = () => node.querySelectorAll('.lx-reveal:not(.is-in)').forEach((item) => {
      if (seen.has(item)) return;
      seen.add(item);
      reveal.observe(item);
    });
    scan();
    const mutations = new MutationObserver(scan);
    mutations.observe(node, { childList: true, subtree: true });
    return () => { reveal.disconnect(); mutations.disconnect(); };
  }, [root]);
}

export function SplitTitle({ as: Tag = 'h1', className, lines }) {
  return <Tag className={className}>{lines.map((line, index) =>
    <span className="lx-split-line" key={line} style={{ '--d': index }}><span>{line}</span>{index < lines.length - 1 ? ' ' : ''}</span>)}</Tag>;
}

/* ---------- Brand ---------- */

export function Brand({ onClick }) {
  return <a className="lx-brand" href="#trang-chu" aria-label="Trang chủ VinFast" onClick={(event) => {
    if (!onClick) return;
    event.preventDefault();
    onClick();
  }}>
    <Image src="/vinfast-official-logo.png" alt="" width={39} height={36} /><span>VINFAST</span>
  </a>;
}

export function PortalAvatar({ name, version, large = false }) {
  return <span className={`lx-avatar${large ? ' lx-avatar--lg' : ''}`}>{version
    ? <img src={`/api/v1/sales-copilot/customer/me/avatar?v=${encodeURIComponent(version)}`} alt="" />
    : (name || '?').trim().slice(0, 1).toUpperCase()}</span>;
}

/* ---------- Header ---------- */

export const PRIMARY_NAV = [
  ['overview', 'Trang chủ'], ['vehicles', 'Khám phá xe'], ['models', 'Dòng xe'], ['compare', 'So sánh xe'],
  ['chat', 'Tư vấn'], ['showrooms', 'Showroom'],
];
export const ACCOUNT_NAV = [
  ['account', 'Tổng quan tài khoản'], ['appointments', 'Lịch hẹn'], ['favorites', 'Xe quan tâm'],
  ['chat', 'Hội thoại'], ['profile', 'Hồ sơ cá nhân'], ['booking', 'Đặt lịch tư vấn'],
];
const ACCOUNT_TABS = new Set(['account', 'appointments', 'favorites', 'profile']);

export function PortalHeader({ tab, onNavigate, onModel, vehicles, notificationButton, unread, name, username, avatarVersion, onLogout, overHero }) {
  const [panel, setPanel] = useState('');
  const [overlay, setOverlay] = useState('');
  const [scrolled, setScrolled] = useState(false);
  const [hover, setHover] = useState(null);
  const [query, setQuery] = useState('');
  const header = useRef(null);
  const dialog = useRef(null);
  const searchInput = useRef(null);
  const lineup = vehicles.filter((vehicle) => vehicle.model);
  const previewModel = hover || lineup[0]?.model;
  const needle = searchKey(query.trim());
  const results = lineup.filter((vehicle) => searchKey(`${vehicle.model} ${vehicle.name} ${vehicle.segment}`).includes(needle));

  useEffect(() => {
    const update = () => setScrolled(window.scrollY > 24);
    update();
    window.addEventListener('scroll', update, { passive: true });
    return () => window.removeEventListener('scroll', update);
  }, []);

  useEffect(() => {
    if (!panel) return undefined;
    const outside = (event) => { if (!header.current?.contains(event.target)) setPanel(''); };
    const escape = (event) => {
      if (event.key !== 'Escape') return;
      header.current?.querySelector(`[aria-controls="lx-${panel}"]`)?.focus();
      setPanel('');
    };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape);
    return () => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', escape); };
  }, [panel]);

  useEffect(() => { if (overlay === 'search') searchInput.current?.focus(); }, [overlay]);

  function openOverlay(mode) {
    setPanel('');
    setOverlay(mode);
    dialog.current?.showModal();
  }
  function closeAll() {
    setPanel('');
    dialog.current?.close();
  }
  function go(target) {
    closeAll();
    onNavigate(target);
  }
  function viewModel(vehicle) {
    closeAll();
    onModel(vehicle);
  }

  const current = (key) => (key === tab || (key === 'vehicles' && tab === 'model')) ? 'page' : undefined;

  return <>
    <header ref={header} className="lx-header" data-solid={scrolled || !overHero || undefined} data-open={panel || undefined}>
      <Brand onClick={() => go('overview')} />
      <nav className="lx-nav" aria-label="Điều hướng chính">
        {PRIMARY_NAV.map(([key, label]) => key === 'models'
          ? <button key={key} type="button" aria-expanded={panel === 'models'} aria-controls="lx-models"
            onClick={() => setPanel(panel === 'models' ? '' : 'models')}>{label} <ChevronDown size={13} /></button>
          : <button key={key} type="button" aria-current={current(key)} onClick={() => go(key)}>
            {label}{key === 'chat' && unread > 0 && <span className="lx-nav-count" aria-label={`${unread} tin chưa đọc`}>{unread}</span>}
          </button>)}
      </nav>
      <div className="lx-header-tools">
        <button type="button" className="lx-icon-btn" aria-label="Tìm mẫu xe" aria-haspopup="dialog" onClick={() => openOverlay('search')}><Search size={19} /></button>
        {notificationButton}
        <button type="button" className="lx-account-btn lx-hide-sm" aria-label="Tài khoản" aria-expanded={panel === 'account'} aria-controls="lx-account"
          onClick={() => setPanel(panel === 'account' ? '' : 'account')}>
          <PortalAvatar name={name} version={avatarVersion} /><span className="lx-account-label">Tài khoản</span>
        </button>
        <button type="button" className="lx-icon-btn lx-menu-btn" aria-label="Mở menu" aria-haspopup="dialog" onClick={() => openOverlay('menu')}><Menu size={22} /></button>
      </div>

      {panel === 'models' && <div className="lx-mega" id="lx-models">
        <div className="lx-wrap lx-mega-inner">
          <div className="lx-mega-list">
            <p className="lx-label" style={{ color: 'var(--color-lx-muted-dark)', marginBottom: 12 }}>Dòng xe VinFast</p>
            {lineup.map((vehicle) => <button key={vehicle.model} type="button" data-active={vehicle.model === previewModel || undefined}
              onMouseEnter={() => setHover(vehicle.model)} onFocus={() => setHover(vehicle.model)} onClick={() => viewModel(vehicle)}>
              <strong>{vehicle.name}</strong><small>{vehicle.segment}</small>
            </button>)}
            {!lineup.length && <p className="lx-loader">Đang tải dòng xe</p>}
          </div>
          {previewModel && <div className="lx-mega-preview">
            <ModelStage key={previewModel} model={previewModel} sizes="60vw" />
            <div className="lx-mega-preview-copy">
              <p className="lx-muted" style={{ color: 'var(--color-lx-muted-dark)' }}>{TAGLINES[previewModel]?.line}</p>
              <button type="button" className="lx-link" onClick={() => go('vehicles')}>Xem tất cả dòng xe <ArrowRight size={15} /></button>
            </div>
          </div>}
        </div>
      </div>}

      {panel === 'account' && <div className="lx-dropdown" id="lx-account">
        <div className="lx-dropdown-head"><PortalAvatar name={name} version={avatarVersion} /><div><strong>{name}</strong><small>{username}</small></div></div>
        <nav aria-label="Tài khoản">
          {ACCOUNT_NAV.map(([key, label]) => <button key={key} type="button" aria-current={tab === key ? 'page' : undefined} onClick={() => go(key)}>
            {label} <ArrowRight size={14} /></button>)}
        </nav>
        <hr />
        <button type="button" onClick={() => { closeAll(); onLogout(); }}>Đăng xuất <LogOut size={14} /></button>
      </div>}
    </header>

    <dialog ref={dialog} className="lx-overlay" aria-label={overlay === 'search' ? 'Tìm mẫu xe' : 'Menu điều hướng'}
      onClose={() => { setOverlay(''); setQuery(''); }}>
      <div className="lx-overlay-top">
        <Brand onClick={() => go('overview')} />
        <button type="button" className="lx-icon-btn" aria-label="Đóng" onClick={() => dialog.current?.close()}><X size={24} /></button>
      </div>
      <div className="lx-overlay-body">
        {overlay === 'search' ? <div>
          <div className="lx-search-field">
            <label htmlFor="lx-search-input">Tìm mẫu xe</label>
            <input id="lx-search-input" ref={searchInput} type="search" value={query} placeholder="VF 8, SUV, 7 chỗ…" onChange={(event) => setQuery(event.target.value)} />
          </div>
          <ul className="lx-search-results">
            {results.map((vehicle) => <li key={vehicle.model}><button type="button" onClick={() => viewModel(vehicle)} aria-label={vehicle.name}>
              <ModelStage model={vehicle.model} word={false} sizes="300px" /><strong>{vehicle.name}</strong><small>{vehicle.segment}</small>
            </button></li>)}
          </ul>
          {!results.length && <p role="status" style={{ marginTop: 32, color: 'var(--color-lx-muted-dark)' }}>
            {lineup.length ? 'Chưa có mẫu xe phù hợp.' : 'Danh mục xe chưa sẵn sàng.'}</p>}
        </div> : <>
          <nav className="lx-overlay-nav" aria-label="Menu chính">
            {PRIMARY_NAV.map(([key, label], index) => <button key={key} type="button" style={{ '--i': index }}
              aria-current={current(key)} onClick={() => go(key === 'models' ? 'vehicles' : key)}>
              {label}{key === 'chat' && unread > 0 ? ` (${unread})` : ''} <ArrowUpRight size={22} />
            </button>)}
          </nav>
          <div className="lx-overlay-sub">
            {ACCOUNT_NAV.filter(([key]) => key !== 'chat').map(([key, label]) => <button key={key} type="button" aria-current={tab === key ? 'page' : undefined}
              onClick={() => go(key)}>{label}</button>)}
            <button type="button" onClick={() => { dialog.current?.close(); onLogout(); }}>Đăng xuất</button>
          </div>
        </>}
      </div>
    </dialog>
  </>;
}
export const isAccountTab = (tab) => ACCOUNT_TABS.has(tab);

/* ---------- Page hero ---------- */

export function PageHero({ eyebrow, title, lead, image, fallback, alt = '', short = false, children }) {
  return <section className={`lx-pagehero${short ? ' lx-pagehero--short' : ''}`}>
    {image && <div className="lx-pagehero-media"><LuxImage src={image} fallback={fallback} alt={alt} preload /></div>}
    <div className="lx-wrap lx-pagehero-copy">
      {eyebrow && <p className="lx-label">{eyebrow}</p>}
      <SplitTitle className="lx-h1" lines={Array.isArray(title) ? title : [title]} />
      {lead && <p className="lx-lead">{lead}</p>}
      {children}
    </div>
  </section>;
}

export function PageTop({ eyebrow, title, lead, onBack, backLabel = 'Quay lại', children }) {
  return <section className="lx-page-top">
    <div className="lx-wrap">
      {onBack && <button type="button" className="lx-back" onClick={onBack}><ArrowRight size={14} style={{ transform: 'rotate(180deg)' }} /> {backLabel}</button>}
      {eyebrow && <p className="lx-label">{eyebrow}</p>}
      <h1 className="lx-h1">{title}</h1>
      {lead && <p className="lx-lead">{lead}</p>}
      {children}
    </div>
  </section>;
}

/* ---------- Footer ---------- */

export function PortalFooter({ onNavigate, advisorName }) {
  const link = (key, label) => <button type="button" onClick={() => onNavigate(key)}>{label}</button>;
  return <footer className="lx-footer">
    <div className="lx-wrap">
      <div className="lx-footer-top">
        <div>
          <Brand onClick={() => onNavigate('overview')} />
          <p style={{ maxWidth: 340 }}>Nền tảng trải nghiệm và tư vấn xe điện VinFast — khám phá, so sánh và đặt lịch cùng tư vấn viên của bạn.</p>
          <div className="lx-social" aria-label="Mạng xã hội">
            <a href="https://www.facebook.com/VinFastAuto.Official" target="_blank" rel="noreferrer" aria-label="Facebook">FB</a>
            <a href="https://www.youtube.com/@VinFastAuto" target="_blank" rel="noreferrer" aria-label="YouTube">YT</a>
            <a href="https://www.instagram.com/vinfastauto.official" target="_blank" rel="noreferrer" aria-label="Instagram">IG</a>
          </div>
        </div>
        <div>
          <h2>Khám phá</h2>
          {link('vehicles', 'Dòng xe')}
          {link('compare', 'So sánh xe')}
          {link('showrooms', 'Showroom')}
          {link('booking', 'Đặt lịch tư vấn')}
        </div>
        <div>
          <h2>Tài khoản</h2>
          {link('account', 'Tổng quan')}
          {link('appointments', 'Lịch hẹn')}
          {link('favorites', 'Xe quan tâm')}
          {link('chat', advisorName ? `Nhắn ${advisorName}` : 'Tư vấn')}
        </div>
        <div>
          <h2>Liên hệ</h2>
          <a href="tel:1900232389">Hotline 1900 23 23 89</a>
          <a href="mailto:support.vn@vinfastauto.com">support.vn@vinfastauto.com</a>
          <a href={WARRANTY_URL} target="_blank" rel="noreferrer">Chính sách bảo hành</a>
        </div>
      </div>
      <div className="lx-footer-bottom">
        <span>© {new Date().getFullYear()} VinFast. Bảo lưu mọi quyền.</span>
        <nav aria-label="Chính sách">
          <a href="https://vinfastauto.com/vn_vi/dieu-khoan-phap-ly" target="_blank" rel="noreferrer">Điều khoản sử dụng</a>
          <a href="https://vinfastauto.com/vn_vi/privacy-policy" target="_blank" rel="noreferrer">Chính sách bảo mật</a>
        </nav>
      </div>
    </div>
  </footer>;
}
