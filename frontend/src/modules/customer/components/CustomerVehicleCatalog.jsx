import { useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, ArrowUpRight, CalendarDays, Heart, Plus, X } from 'lucide-react';
import { LuxImage, ModelStage, PageHero, PageTop, SplitTitle } from './PortalChrome';
import {
  formatRange, formatVehiclePrice, galleryImages, groupOf, GROUPS, sceneImage, searchKey, SPEC_GROUPS, SPEC_ROWS, specRow,
  TAGLINES, WARRANTY_PDF, WARRANTY_URL,
} from './portalContent';

export { formatVehiclePrice };

const prices = [
  ['Dưới 500 triệu', 0, 500_000_000], ['500 triệu – dưới 1 tỷ', 500_000_000, 1_000_000_000], ['Từ 1 tỷ', 1_000_000_000, Infinity],
];

export function SaveVehicle({ model, saved, onFavorite, label = false }) {
  return <button className={label ? 'lx-link lx-save-link' : 'lx-save'} type="button" aria-pressed={saved} aria-label={`${saved ? 'Bỏ lưu' : 'Lưu'} ${model}`}
    onClick={() => onFavorite(model, !saved)}><Heart size={label ? 15 : 19} fill={saved ? 'currentColor' : 'none'} />{label && (saved ? 'Đã lưu' : 'Lưu xe')}</button>;
}

function CatalogState({ catalog, empty }) {
  if (catalog.isRefreshing && !catalog.data) return <div className="lx-lineup" role="status" aria-label="Đang tải danh mục xe">
    {[0, 1].map((index) => <div key={index} className="lx-skeleton lx-lineup-skeleton" />)}</div>;
  if (catalog.error) return <p className="lx-notice" data-tone="error" role="alert">{catalog.error}<button type="button" onClick={catalog.reload}>Thử lại</button></p>;
  return empty;
}

function LineupRow({ vehicle, index, saved, onFavorite, onDetail, onBooking, compare, savedOnly }) {
  const tagline = TAGLINES[vehicle.model];
  return <article className="lx-lineup-row lx-reveal" data-flip={index % 2 === 1 || undefined} aria-labelledby={`lx-row-${vehicle.model}`}>
    <button type="button" className="lx-lineup-visual lx-zoom" onClick={() => onDetail(vehicle)} aria-label={`Xem ${vehicle.name}`}>
      <ModelStage model={vehicle.model} light sizes="(max-width: 900px) 100vw, 58vw" />
    </button>
    <div className="lx-lineup-copy">
      <div className="lx-lineup-top">
        <span className="lx-lineup-index">{String(index + 1).padStart(2, '0')}</span>
        <SaveVehicle model={vehicle.model} saved={saved} onFavorite={onFavorite} />
      </div>
      <p className="lx-label" data-plain>{vehicle.segment}{groupOf(vehicle.model) ? ` · ${groupOf(vehicle.model).label}` : ''}</p>
      <h2 id={`lx-row-${vehicle.model}`} className="lx-h2">{vehicle.name}</h2>
      {tagline && <p className="lx-muted">{tagline.line}</p>}
      <dl className="lx-facts">
        <div><dt>Giá từ</dt><dd>{formatVehiclePrice(vehicle.list_price_vnd)}</dd></div>
        <div><dt>Quãng đường</dt><dd>{formatRange(vehicle.range_km) || 'Đang cập nhật'}</dd></div>
        <div><dt>Số chỗ</dt><dd>{vehicle.seats} chỗ</dd></div>
      </dl>
      <div className="lx-actions">
        <button className="lx-btn lx-btn--solid" type="button" onClick={() => onDetail(vehicle)}>Xem chi tiết <ArrowRight size={16} /></button>
        <button type="button" className="lx-link" onClick={() => onBooking('consultation', vehicle.model)}>{savedOnly ? 'Đặt lịch tư vấn' : 'Đăng ký tư vấn'}</button>
        {compare}
      </div>
    </div>
  </article>;
}

export function CustomerVehicleCatalog({ catalog, savedOnly, favorites, onFavorite, onDetail, onExplore, onBooking, compareList = [], onToggleCompare, onCompare, initialGroup }) {
  const [group, setGroup] = useState(initialGroup || '');
  const [filters, setFilters] = useState({ query: '', usage: '', price: '', sort: 'name' });
  const vehicles = catalog.data || [];
  const price = filters.price === '' ? null : prices[Number(filters.price)];
  const groupModels = GROUPS.find((item) => item.id === group)?.models;
  const list = vehicles.filter((vehicle) => (!savedOnly || favorites.includes(vehicle.model))
    && (!groupModels || groupModels.includes(vehicle.model))
    && (!filters.usage || vehicle.usage === filters.usage)
    && (!price || (vehicle.list_price_vnd != null && vehicle.list_price_vnd >= price[1] && vehicle.list_price_vnd < price[2]))
    && searchKey(`${vehicle.model} ${vehicle.name} ${vehicle.segment}`).includes(searchKey(filters.query.trim())))
    .sort((a, b) => filters.sort === 'name' ? a.name.localeCompare(b.name, 'vi', { numeric: true })
      : (a.list_price_vnd == null) - (b.list_price_vnd == null)
        || (filters.sort === 'low' ? 1 : -1) * ((a.list_price_vnd || 0) - (b.list_price_vnd || 0)));
  const filtered = group || filters.query || filters.usage || filters.price;
  const set = (key, value) => setFilters((state) => ({ ...state, [key]: value }));
  const selection = compareList.map((model) => vehicles.find((vehicle) => vehicle.model === model)).filter(Boolean);

  const rows = list.map((vehicle, index) => {
    const checked = compareList.includes(vehicle.model);
    return <LineupRow key={vehicle.model} vehicle={vehicle} index={index} saved={favorites.includes(vehicle.model)} savedOnly={savedOnly}
      onFavorite={onFavorite} onDetail={onDetail} onBooking={onBooking}
      compare={onToggleCompare && <label className="lx-check"><input type="checkbox" checked={checked} aria-label={`So sánh ${vehicle.model}`}
        disabled={compareList.length >= 3 && !checked} onChange={(event) => onToggleCompare(vehicle.model, event.target.checked)} /> So sánh</label>} />;
  });

  const empty = <div className="lx-state lx-state--center">
    <p className="lx-h3">{savedOnly ? 'Bạn chưa lưu mẫu xe nào.' : 'Chưa tìm thấy dòng xe phù hợp.'}</p>
    {savedOnly ? <button className="lx-btn lx-btn--solid" type="button" onClick={onExplore}>Khám phá xe <ArrowRight size={16} /></button>
      : filtered && <button className="lx-btn" type="button" onClick={() => { setGroup(''); setFilters({ query: '', usage: '', price: '', sort: 'name' }); }}>Xóa bộ lọc</button>}
  </div>;

  if (savedOnly) return <section className="cv-catalog" aria-labelledby="lx-saved-title">
    <div className="lx-account-head"><div><p className="lx-label">Bộ sưu tập của bạn</p><h2 id="lx-saved-title" className="lx-h2">Xe quan tâm</h2></div>
      <p className="lx-muted">Xem lại các mẫu xe bạn đã lưu.</p></div>
    {rows.length ? <div className="lx-lineup lx-lineup--compact">{rows}</div> : <CatalogState catalog={catalog} empty={empty} />}
    <CompareTray selection={selection} onToggle={onToggleCompare} onCompare={onCompare} />
  </section>;

  return <>
    <PageHero eyebrow="Khám phá xe" title={['Dòng xe', 'VinFast']} image="/vehicles/user/vf-lineup.jpg" fallback="/vehicles/user/vf6-lineup.webp"
      alt="Dàn xe điện VinFast" lead="Từ SUV mini đô thị đến SUV bảy chỗ cao cấp — tìm chiếc xe điện dành cho bạn." />
    <section className="lx-section-tight cv-catalog">
      <div className="lx-wrap">
        <div className="lx-explore-bar">
          <div className="lx-tabs" role="group" aria-label="Phân khúc">
            {[['', 'Tất cả'], ...GROUPS.map((item) => [item.id, item.label])].map(([value, label]) =>
              <button key={value || 'all'} type="button" aria-pressed={group === value} onClick={() => setGroup(value)}>{label}</button>)}
          </div>
          <div className="lx-explore-filters">
            <label className="lx-field lx-search-wrap"><span>Tìm kiếm</span>
              <input aria-label="Tìm dòng xe" placeholder="Tên hoặc dòng xe" value={filters.query} onChange={(event) => set('query', event.target.value)} /></label>
            <label className="lx-field"><span>Khoảng giá</span>
              <select aria-label="Khoảng giá" value={filters.price} onChange={(event) => set('price', event.target.value)}>
                <option value="">Mọi mức giá</option>{prices.map(([label], index) => <option key={label} value={index}>{label}</option>)}
              </select></label>
            <label className="lx-field"><span>Nhu cầu</span>
              <select aria-label="Nhu cầu sử dụng" value={filters.usage} onChange={(event) => set('usage', event.target.value)}>
                <option value="">Mọi nhu cầu</option>{[...new Set(vehicles.map((vehicle) => vehicle.usage))].map((usage) => <option key={usage}>{usage}</option>)}
              </select></label>
            <label className="lx-field"><span>Sắp xếp</span>
              <select aria-label="Sắp xếp xe" value={filters.sort} onChange={(event) => set('sort', event.target.value)}>
                <option value="name">Tên xe</option><option value="low">Giá thấp đến cao</option><option value="high">Giá cao đến thấp</option>
              </select></label>
          </div>
          <div className="lx-explore-count">
            <p role="status">{catalog.data ? `${list.length} mẫu xe` : ''}</p>
            {filtered && <button type="button" className="lx-link" onClick={() => { setGroup(''); setFilters({ query: '', usage: '', price: '', sort: filters.sort }); }}>Xóa bộ lọc</button>}
          </div>
        </div>
        {rows.length ? <div className="lx-lineup">{rows}</div> : <CatalogState catalog={catalog} empty={empty} />}
      </div>
    </section>
    <CompareTray selection={selection} onToggle={onToggleCompare} onCompare={onCompare} />
  </>;
}

function CompareTray({ selection, onToggle, onCompare }) {
  if (!selection.length || !onToggle) return null;
  return <aside className="lx-tray" aria-label="Xe đã chọn để so sánh">
    <div className="lx-wrap lx-tray-inner">
      <p className="lx-label" data-plain>{selection.length} xe đã chọn</p>
      <div className="lx-tray-items">{selection.map((vehicle) => <button type="button" key={vehicle.model}
        aria-label={`Bỏ chọn ${vehicle.model}`} onClick={() => onToggle(vehicle.model, false)}>{vehicle.model} <X size={14} /></button>)}</div>
      <button className="lx-btn lx-btn--solid lx-btn--sm" type="button" disabled={selection.length < 2} onClick={onCompare}>
        So sánh ({selection.length}/3) <ArrowRight size={15} /></button>
    </div>
  </aside>;
}

/* ===================== Vehicle detail ===================== */

const DETAIL_NAV = [['tong-quan', 'Tổng quan'], ['thu-vien', 'Thư viện'], ['ngoai-that', 'Ngoại thất'], ['noi-that', 'Nội thất'],
  ['cong-nghe-xe', 'Công nghệ'], ['thong-so', 'Thông số'], ['bao-hanh', 'Bảo hành']];

function Gallery({ vehicle }) {
  const images = galleryImages(vehicle.model);
  const track = useRef(null);
  const [current, setCurrent] = useState(0);
  function go(index) {
    const next = Math.max(0, Math.min(images.length - 1, index));
    track.current?.children[next]?.scrollIntoView({ behavior: 'smooth', inline: 'start', block: 'nearest' });
    setCurrent(next);
  }
  return <section id="thu-vien" className="lx-section lx-anchor" aria-labelledby="lx-gallery-title">
    <div className="lx-wrap lx-head lx-reveal">
      <div><p className="lx-label">Thư viện hình ảnh</p><h2 id="lx-gallery-title" className="lx-h2">{vehicle.name}</h2></div>
      <div className="lx-gallery-controls">
        <span>{String(current + 1).padStart(2, '0')} / {String(images.length).padStart(2, '0')}</span>
        <button type="button" className="lx-icon-btn lx-ring" aria-label="Ảnh trước" disabled={current === 0} onClick={() => go(current - 1)}><ArrowLeft size={18} /></button>
        <button type="button" className="lx-icon-btn lx-ring" aria-label="Ảnh tiếp theo" disabled={current === images.length - 1} onClick={() => go(current + 1)}><ArrowRight size={18} /></button>
      </div>
    </div>
    <div ref={track} className="lx-gallery" aria-label="Ảnh ngoại thất" tabIndex={0} onScroll={(event) => {
      const node = event.currentTarget;
      const width = node.firstElementChild?.getBoundingClientRect().width || 1;
      setCurrent(Math.round(node.scrollLeft / width));
    }}>
      {images.map((src, index) => <figure key={src} className={index === 0 ? 'lx-gallery-item lx-gallery-item--stage' : 'lx-gallery-item'}>
        {index === 0 ? <ModelStage model={vehicle.model} light word={false} sizes="80vw" />
          : <div className="lx-media"><LuxImage src={src} alt={`${vehicle.name} · Ảnh ${index + 1}`} sizes="(max-width: 900px) 90vw, 75vw" /></div>}
      </figure>)}
    </div>
  </section>;
}

export function CustomerVehicleDetails({ vehicle, catalog, saved, onFavorite, onBack, onBooking, onCompare, onModel }) {
  const [trim, setTrim] = useState(0);
  if (!vehicle) return <>
    <PageTop eyebrow="Dòng xe" title="Chi tiết xe" onBack={onBack} backLabel="Tất cả dòng xe" />
    <section className="lx-section-tight"><div className="lx-wrap">
      {catalog.isRefreshing && !catalog.data ? <p className="lx-loader" role="status">Đang tải thông tin xe</p>
        : catalog.error ? <p className="lx-notice" data-tone="error" role="alert">{catalog.error}<button type="button" onClick={catalog.reload}>Thử lại</button></p>
        : <div className="lx-state"><p>Mẫu xe này hiện không có trong danh mục.</p><button className="lx-btn" type="button" onClick={onBack}>Xem dòng xe khác</button></div>}
    </div></section>
  </>;

  const variant = vehicle.variants?.[trim];
  const scene = sceneImage(vehicle.model);
  const tagline = TAGLINES[vehicle.model];
  const lineup = catalog.data || [];
  const next = lineup[(lineup.findIndex((item) => item.model === vehicle.model) + 1) % lineup.length];
  const value = (key) => specRow(key)[2](vehicle);
  const specValues = (key) => value(key) || 'Đang cập nhật';
  const gallery = galleryImages(vehicle.model);
  const exteriorImage = gallery[2] || gallery[1];

  return <div className="lx-detail">
    <section className="lx-detail-hero lx-dark" id="tong-quan" aria-label={vehicle.name}>
      {scene ? <div className="lx-detail-hero-media"><LuxImage src={scene} alt={vehicle.name} preload /></div>
        : <ModelStage model={vehicle.model} className="lx-detail-hero-stage" sizes="100vw" preload />}
      <div className="lx-wrap lx-detail-hero-copy">
        <button type="button" className="lx-back" onClick={onBack}><ArrowLeft size={14} /> Tất cả dòng xe</button>
        <p className="lx-label">{vehicle.segment}</p>
        <SplitTitle className="lx-display" lines={[vehicle.name]} />
        {tagline && <p className="lx-lead">{tagline.line}</p>}
        <div className="lx-actions">
          <button type="button" className="lx-btn lx-btn--solid" onClick={() => onBooking('test_drive', vehicle.model)}>Đặt lịch lái thử <ArrowRight size={16} /></button>
          <button type="button" className="lx-btn" onClick={() => onBooking('consultation', vehicle.model)}>Đăng ký tư vấn</button>
        </div>
      </div>
      <dl className="lx-wrap lx-detail-facts">
        <div><dt>Giá tham khảo từ</dt><dd>{formatVehiclePrice(vehicle.list_price_vnd)}</dd></div>
        <div><dt>Quãng đường tối đa</dt><dd>{formatRange(vehicle.range_km) || 'Đang cập nhật'}</dd></div>
        <div><dt>Số chỗ ngồi</dt><dd>{vehicle.seats} chỗ</dd></div>
        <div><dt>Công suất</dt><dd>{specValues('power')}</dd></div>
      </dl>
    </section>

    <nav className="lx-subnav" aria-label={`Mục lục ${vehicle.name}`}>
      <div className="lx-wrap lx-subnav-inner">
        <strong>{vehicle.name}</strong>
        <div className="lx-subnav-links">{DETAIL_NAV.map(([anchor, label]) => <a key={anchor} href={`#${anchor}`}>{label}</a>)}</div>
        <button type="button" className="lx-btn lx-btn--solid lx-btn--sm" onClick={() => onBooking('test_drive', vehicle.model)}>Lái thử</button>
      </div>
    </nav>

    <section className="lx-section lx-detail-intro">
      <div className="lx-wrap lx-grid-2">
        <div className="lx-reveal"><p className="lx-label">{vehicle.name}</p>
          <h2 className="lx-h2">{tagline?.line || vehicle.segment}</h2></div>
        <div className="lx-reveal" style={{ '--d': 1 }}>
          <p className="lx-lead">{tagline?.text}</p>
          <div className="lx-actions" style={{ marginTop: 32 }}>
            <SaveVehicle model={vehicle.model} saved={saved} onFavorite={onFavorite} label />
            <button type="button" className="lx-link" onClick={() => onCompare(vehicle.model)}>So sánh với xe khác <ArrowUpRight size={14} /></button>
          </div>
        </div>
      </div>
    </section>

    <Gallery vehicle={vehicle} />

    <section id="ngoai-that" className="lx-section lx-mist lx-anchor">
      <div className="lx-wrap lx-split">
        <div className="lx-split-media lx-reveal"><div className="lx-media lx-zoom">
          <LuxImage src={exteriorImage} alt={`Ngoại thất ${vehicle.name}`} sizes="(max-width: 900px) 100vw, 55vw" /></div></div>
        <div className="lx-split-copy lx-reveal" style={{ '--d': 1 }}>
          <p className="lx-label">Thiết kế ngoại thất</p>
          <h2 className="lx-h2">Đường nét<br />đặc trưng VinFast</h2>
          <p className="lx-muted">Dải đèn định vị hình chữ V, tỷ lệ thân xe cân đối và bề mặt liền mạch tạo nên nhận diện thuần điện của {vehicle.name}.</p>
          <dl className="lx-spec-list">
            <div><dt>Kích thước tổng thể</dt><dd>{specValues('dimensions')}</dd></div>
            <div><dt>Phân khúc</dt><dd>{vehicle.segment}</dd></div>
          </dl>
        </div>
      </div>
    </section>

    <section id="noi-that" className="lx-section lx-dark lx-anchor">
      <div className="lx-wrap">
        <div className="lx-head lx-reveal"><div><p className="lx-label">Thiết kế nội thất</p><h2 className="lx-h2">Không gian<br />cho mọi hành trình</h2></div>
          <p className="lx-lead">Khoang cabin tối giản, vật liệu tinh tế và công nghệ được bố trí hợp lý quanh người lái.</p></div>
        <div className="lx-bignums">
          <div className="lx-reveal"><span>{vehicle.seats}</span><p>Chỗ ngồi</p></div>
          {value('comfort') && <div className="lx-reveal" style={{ '--d': 1 }}><span className="lx-bignum-text">{value('comfort')}</span><p>Tiện nghi nổi bật</p></div>}
          <div className="lx-reveal" style={{ '--d': 2 }}><span className="lx-bignum-text">{vehicle.usage}</span><p>Nhu cầu phù hợp</p></div>
          {formatRange(vehicle.range_km) && <div className="lx-reveal" style={{ '--d': 3 }}><span className="lx-bignum-text">{formatRange(vehicle.range_km)}</span><p>Mỗi lần sạc đầy</p></div>}
        </div>
      </div>
    </section>

    <section id="cong-nghe-xe" className="lx-section lx-anchor">
      <div className="lx-wrap">
        <div className="lx-head lx-reveal"><div><p className="lx-label">Công nghệ & tiện nghi</p><h2 className="lx-h2">Vận hành thông minh</h2></div></div>
        <div className="lx-grid-3 lx-pillars">
          {[['Vận hành', [['Công suất', 'power']]],
            ['Pin & sạc', [['Dung lượng pin', 'battery'], ['Quãng đường', 'range'], ['Thời gian sạc', 'charging']]],
            ['An toàn & hỗ trợ lái', [['An toàn · Túi khí', 'safety'], ['Hỗ trợ lái', 'assist']]]].map(([title, items], index) =>
            <article key={title} className="lx-pillar lx-reveal" style={{ '--d': index }}>
              <span className="lx-group-index">0{index + 1}</span>
              <h3 className="lx-h3">{title}</h3>
              <dl className="lx-spec-list">{items.map(([label, key]) => <div key={key}><dt>{label}</dt><dd>{specValues(key)}</dd></div>)}</dl>
            </article>)}
        </div>
      </div>
    </section>

    <section id="thong-so" className="lx-section lx-mist lx-anchor" aria-labelledby="lx-specs-title">
      <div className="lx-wrap lx-specs">
        <div className="lx-reveal">
          <p className="lx-label">Thông số kỹ thuật</p><h2 id="lx-specs-title" className="lx-h2">{vehicle.name}</h2>
          <div className="lx-price-block">
            <span>Giá tham khảo</span><strong>{formatVehiclePrice(variant?.price_vnd ?? vehicle.list_price_vnd)}</strong>
            {vehicle.price_date && <small>Cập nhật theo bảng giá {vehicle.price_date.split('-').reverse().join('/')}</small>}
          </div>
          {vehicle.variants?.length > 1 && <label className="lx-field cv-trim"><span>Phiên bản và cấu hình</span>
            <select value={trim} onChange={(event) => setTrim(Number(event.target.value))}>
              {vehicle.variants.map((item, index) => <option key={index} value={index}>{item.trim}{item.configuration !== item.trim ? ` · ${item.configuration}` : ''}</option>)}
            </select>
          </label>}
        </div>
        <div className="lx-reveal" style={{ '--d': 1 }}>
          {SPEC_GROUPS.map(([title, keys]) => <div key={title} className="lx-spec-group">
            <h3>{title}</h3>
            <dl className="lx-spec-list">{keys.map((key) => {
              const [, label, get] = specRow(key);
              const shown = key === 'price' ? formatVehiclePrice(variant?.price_vnd ?? vehicle.list_price_vnd) : get(vehicle) || 'Đang cập nhật';
              return <div key={key}><dt>{label}</dt><dd>{shown}</dd></div>;
            })}</dl>
          </div>)}
          <p className="lx-small lx-muted" style={{ marginTop: 24 }}>Thông số áp dụng tùy phiên bản. Giá thực tế và trang bị cần đối chiếu với showroom.</p>
          {vehicle.spec_source?.startsWith('https://') && <a className="lx-link" href={vehicle.spec_source} target="_blank" rel="noreferrer">Nguồn thông số chính hãng <ArrowUpRight size={14} /></a>}
        </div>
      </div>
    </section>

    <section id="bao-hanh" className="lx-section lx-anchor">
      <div className="lx-wrap lx-grid-2">
        <div className="lx-reveal"><p className="lx-label">Chính sách bảo hành</p><h2 className="lx-h2">An tâm trên<br />mọi hành trình</h2></div>
        <div className="lx-reveal" style={{ '--d': 1 }}>
          <p className="lx-lead">Xe ô tô điện VinFast được bảo hành theo chính sách chính hãng tại hệ thống xưởng dịch vụ toàn quốc. Điều kiện và thời hạn áp dụng theo từng dòng xe.</p>
          <div className="lx-actions" style={{ marginTop: 32 }}>
            <a className="lx-btn" href={WARRANTY_PDF} target="_blank" rel="noreferrer">Tài liệu bảo hành <ArrowUpRight size={15} /></a>
            <a className="lx-link" href={WARRANTY_URL} target="_blank" rel="noreferrer">Trang chính sách VinFast <ArrowUpRight size={14} /></a>
          </div>
        </div>
      </div>
    </section>

    <section className="lx-dark lx-detail-cta">
      <div className="lx-wrap lx-detail-cta-inner">
        <div className="lx-reveal"><p className="lx-label">Trải nghiệm thực tế</p><h2 className="lx-h1">Cầm lái<br />{vehicle.name}</h2></div>
        <div className="lx-actions lx-reveal" style={{ '--d': 1 }}>
          <button type="button" className="lx-btn lx-btn--solid" onClick={() => onBooking('test_drive', vehicle.model)}><CalendarDays size={16} /> Đặt lịch lái thử</button>
          <button type="button" className="lx-btn" onClick={() => onBooking('consultation', vehicle.model)}>Đăng ký tư vấn</button>
        </div>
      </div>
      {next && next.model !== vehicle.model && <button type="button" className="lx-next" onClick={() => onModel(next)}>
        <div className="lx-wrap lx-next-inner"><span className="lx-label">Mẫu xe tiếp theo</span><strong>{next.name}</strong><ArrowRight size={22} /></div>
      </button>}
    </section>
  </div>;
}

/* ===================== Compare ===================== */

export function CustomerCompare({ catalog, selection, onChange, onDetail, onBooking, onExplore }) {
  const [onlyDiff, setOnlyDiff] = useState(false);
  const vehicles = catalog.data || [];
  const chosen = selection.map((model) => vehicles.find((vehicle) => vehicle.model === model)).filter(Boolean);
  const slots = [...chosen, ...Array(Math.max(0, Math.min(3, Math.max(2, chosen.length + 1)) - chosen.length)).fill(null)];
  const columns = { '--cols': Math.max(chosen.length, 1) };
  function setSlot(index, model) {
    const next = chosen.map((vehicle) => vehicle.model);
    if (!model) next.splice(index, 1);
    else next[index] = model;
    onChange([...new Set(next.filter(Boolean))].slice(0, 3));
  }
  const rowsFor = (keys) => keys.map((key) => {
    const [, label, get] = SPEC_ROWS.find(([id]) => id === key);
    const values = chosen.map((vehicle) => get(vehicle) || 'Đang cập nhật');
    const differs = new Set(values.filter((item) => item !== 'Đang cập nhật')).size > 1;
    return { key, label, values, differs };
  }).filter((row) => !onlyDiff || row.differs);

  return <>
    <PageTop eyebrow="So sánh xe" title="So sánh mẫu xe" lead="Chọn tối đa ba mẫu xe. Những điểm khác biệt được đánh dấu để bạn ra quyết định nhanh hơn." />
    <section className="lx-section-tight lx-compare">
      <div className="lx-wrap">
        {catalog.isRefreshing && !catalog.data && <p className="lx-loader" role="status">Đang tải danh mục xe</p>}
        {catalog.error && <p className="lx-notice" data-tone="error" role="alert">{catalog.error}<button type="button" onClick={catalog.reload}>Thử lại</button></p>}
        {!!vehicles.length && <>
          <div className="lx-cmp-slots" style={{ '--cols': slots.length }}>
            {slots.map((vehicle, index) => <div key={vehicle?.model || `empty-${index}`} className="lx-cmp-slot" data-empty={!vehicle || undefined}>
              <label className="lx-field"><span>Mẫu xe {index + 1}</span>
                <select value={vehicle?.model || ''} onChange={(event) => setSlot(index, event.target.value)} aria-label={`Chọn mẫu xe ${index + 1}`}>
                  <option value="">{vehicle ? 'Bỏ chọn' : 'Thêm mẫu xe'}</option>
                  {vehicles.map((item) => <option key={item.model} value={item.model}
                    disabled={item.model !== vehicle?.model && chosen.some((picked) => picked.model === item.model)}>{item.name}</option>)}
                </select>
              </label>
              {vehicle ? <>
                <button type="button" className="lx-cmp-visual lx-zoom" onClick={() => onDetail(vehicle)} aria-label={`Xem ${vehicle.name}`}>
                  <ModelStage model={vehicle.model} light word={false} sizes="(max-width: 900px) 90vw, 30vw" />
                </button>
                <div className="lx-cmp-name"><h2 className="lx-h3">{vehicle.name}</h2>
                  <button type="button" className="lx-icon-btn" aria-label={`Bỏ ${vehicle.name} khỏi so sánh`} onClick={() => setSlot(index, '')}><X size={16} /></button></div>
                <p className="lx-muted lx-small">{vehicle.segment}</p>
                <div className="lx-actions">
                  <button type="button" className="lx-link" onClick={() => onBooking('test_drive', vehicle.model)}>Lái thử</button>
                  <button type="button" className="lx-link" onClick={() => onDetail(vehicle)}>Chi tiết</button>
                </div>
              </> : <div className="lx-cmp-placeholder"><Plus size={28} strokeWidth={1} /><p>Chọn mẫu xe để so sánh</p></div>}
            </div>)}
          </div>

          {chosen.length < 2 && <div className="lx-state"><p>Chọn ít nhất hai mẫu xe để xem bảng so sánh.</p>
            <button type="button" className="lx-btn" onClick={onExplore}>Khám phá dòng xe</button></div>}

          {chosen.length >= 2 && <div className="lx-cmp-table" role="region" aria-label="Bảng thông số so sánh">
            <div className="lx-cmp-sticky" style={columns} aria-hidden="true">
              <span />{chosen.map((vehicle) => <strong key={vehicle.model}>{vehicle.name}</strong>)}
            </div>
            <label className="lx-check lx-cmp-toggle"><input type="checkbox" checked={onlyDiff} onChange={(event) => setOnlyDiff(event.target.checked)} /> Chỉ hiển thị điểm khác biệt</label>
            {SPEC_GROUPS.map(([title, keys]) => {
              const rows = rowsFor(keys);
              if (!rows.length) return null;
              return <table key={title} className="lx-cmp-group">
                <caption>{title}</caption>
                <thead className="lx-visually-hidden"><tr><th scope="col">Thông tin</th>{chosen.map((vehicle) => <th scope="col" key={vehicle.model}>{vehicle.name}</th>)}</tr></thead>
                <tbody>{rows.map((row) => <tr key={row.key} data-differs={row.differs || undefined} style={columns}>
                  <th scope="row">{row.label}{row.differs && <span className="lx-diff-tag">Khác biệt</span>}</th>
                  {row.values.map((item, index) => <td key={chosen[index].model} data-label={chosen[index].name}>{item}</td>)}
                </tr>)}</tbody>
              </table>;
            })}
            <p className="lx-small lx-muted">Số liệu có thể thay đổi theo phiên bản. Vui lòng đối chiếu với showroom trước khi mua.</p>
          </div>}
        </>}
      </div>
    </section>
  </>;
}
