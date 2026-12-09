import { useEffect, useState } from 'react';
import {
  ArrowDown, ArrowLeft, ArrowLeftRight, ArrowRight, BatteryCharging, CalendarDays, Gauge, Heart, Layers, MapPin, Maximize2,
  MessageCircle, Users,
} from 'lucide-react';
import { publicApi } from '../../../shared/api/publicApi';
import { useLoad } from '../../../shared/hooks/useLoad';
import { LuxImage, ModelStage, SplitTitle } from './PortalChrome';
import {
  FEATURED_MODELS, formatRange, formatVehiclePrice, GROUPS, HERO_SLIDES, TECHNOLOGY,
} from './portalContent';
import { formatAppointment } from './customerPortalDates';
import './portalPages.css';

const SLIDE_MS = 7000;

function HomeHero({ onExplore, onLearn }) {
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  const slide = HERO_SLIDES[index];
  const change = (step) => setIndex((value) => (value + step + HERO_SLIDES.length) % HERO_SLIDES.length);

  useEffect(() => {
    if (paused || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return undefined;
    const timer = window.setTimeout(() => setIndex((value) => (value + 1) % HERO_SLIDES.length), SLIDE_MS);
    return () => window.clearTimeout(timer);
  }, [index, paused]);

  return <section className="lx-hero" aria-label="Xe điện nổi bật" aria-roledescription="carousel"
    onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}
    onFocus={() => setPaused(true)} onBlur={() => setPaused(false)}>
    <div className="lx-hero-media">
      {HERO_SLIDES.map((item, position) => <div key={item.photo} className="lx-hero-frame" data-active={position === index || undefined}
        aria-hidden={position !== index}>
        <LuxImage src={item.photo} fallback={item.fallback} alt={position === index ? item.alt : ''} preload={position === 0} />
      </div>)}
    </div>
    <div className="lx-wrap lx-hero-copy" key={slide.model} aria-live="polite">
      <p className="lx-label">{slide.eyebrow}</p>
      <SplitTitle className="lx-display" lines={slide.title} />
      <p className="lx-lead lx-hero-text">{slide.text}</p>
      <div className="lx-actions">
        <button type="button" className="lx-btn lx-btn--solid" onClick={onExplore}>Khám phá các dòng xe <ArrowRight size={16} /></button>
        <button type="button" className="lx-btn" onClick={() => onLearn(slide.model)}>Tìm hiểu thêm</button>
      </div>
    </div>
    <div className="lx-wrap lx-hero-foot">
      <a className="lx-hero-scroll" href="#mau-xe"><ArrowDown size={16} /> Cuộn để khám phá</a>
      <div className="lx-hero-dots" role="tablist" aria-label="Chọn mẫu xe">
        {HERO_SLIDES.map((item, position) => <button key={item.model} type="button" role="tab" aria-selected={position === index}
          aria-label={`${item.model}, ảnh ${position + 1} trên ${HERO_SLIDES.length}`} onClick={() => setIndex(position)}
          data-running={position === index && !paused ? 'true' : undefined}>
          <span className="lx-hero-dot-bar"><span /></span><span className="lx-hero-dot-label">{item.model}</span>
        </button>)}
      </div>
      <div className="lx-hero-arrows">
        <button type="button" className="lx-icon-btn" aria-label="Ảnh trước" onClick={() => change(-1)}><ArrowLeft size={18} /></button>
        <button type="button" className="lx-icon-btn" aria-label="Ảnh tiếp theo" onClick={() => change(1)}><ArrowRight size={18} /></button>
      </div>
    </div>
  </section>;
}

const first = (values) => values?.[0] || '';

/** Chỉ hiện các dòng có dữ liệu thật; nếu chưa có dòng nào thì báo đang cập nhật. */
function SpecList({ rows }) {
  const filled = rows.filter(([, value]) => value);
  if (!filled.length) return <p className="lx-studio-empty">Thông số đang được cập nhật.</p>;
  return <dl>{filled.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>;
}

/** "Studio" của mẫu xe nổi bật: một xe lớn trên nền sáng, chọn phiên bản để xem giá, thông số thật. */
function ModelStudio({ catalog, favorites = [], onFavorite, onModel, onCompare, onBooking }) {
  const vehicles = catalog.data || [];
  const lineup = FEATURED_MODELS.map((model) => vehicles.find((vehicle) => vehicle.model === model)).filter(Boolean);
  const [active, setActive] = useState('VF 8');
  const [direction, setDirection] = useState(1);
  const [trims, setTrims] = useState({});
  const vehicle = lineup.find((item) => item.model === active) || lineup[0];
  const position = vehicle ? lineup.indexOf(vehicle) : 0;
  function select(model, step) {
    setDirection(step ?? (lineup.findIndex((item) => item.model === model) >= position ? 1 : -1));
    setActive(model);
  }
  const shift = (step) => lineup.length && select(lineup[(position + step + lineup.length) % lineup.length].model, step);
  const variants = vehicle?.variants || [];
  const variant = variants[trims[vehicle?.model] ?? 0];
  const saved = vehicle && favorites.includes(vehicle.model);
  const specs = vehicle?.specs || {};

  return <section id="mau-xe" className="lx-mist lx-studio" aria-labelledby="lx-studio-title">
    <div className="lx-wrap lx-studio-head lx-reveal">
      <div><p className="lx-label">Mẫu xe nổi bật</p><h2 id="lx-studio-title" className="lx-h2">Dòng xe VinFast</h2></div>
      <div className="lx-tabs lx-studio-tabs" role="tablist" aria-label="Chọn mẫu xe">
        {lineup.map((item) => <button key={item.model} type="button" role="tab" aria-selected={item.model === vehicle?.model}
          onClick={() => select(item.model)}>{item.model}</button>)}
      </div>
    </div>
    {catalog.isRefreshing && !catalog.data && <div className="lx-wrap"><div className="lx-skeleton lx-studio-skeleton" role="status" aria-label="Đang tải dòng xe" /></div>}
    {catalog.error && <div className="lx-wrap"><p className="lx-notice" data-tone="error" role="alert">{catalog.error}<button type="button" onClick={catalog.reload}>Thử lại</button></p></div>}
    {vehicle && <>
      <div className="lx-wrap lx-studio-stage" data-direction={direction}>
        <nav className="lx-studio-rail" aria-label="Mẫu xe">
          {lineup.map((item) => <button key={item.model} type="button" aria-current={item.model === vehicle.model || undefined}
            aria-label={item.model} onClick={() => select(item.model)}><span>{item.model}</span></button>)}
        </nav>
        <button type="button" className="lx-studio-car" key={vehicle.model} onClick={() => onModel(vehicle)} aria-label={`Xem chi tiết ${vehicle.name}`}>
          <ModelStage model={vehicle.model} light sizes="(max-width: 900px) 100vw, 70vw" />
          <span className="lx-studio-floor" aria-hidden="true" />
        </button>
        <div className="lx-studio-tools">
          <button type="button" aria-label="Mẫu xe trước" onClick={() => shift(-1)}><ArrowLeft size={18} /></button>
          <button type="button" aria-label="Mẫu xe tiếp theo" onClick={() => shift(1)}><ArrowRight size={18} /></button>
          <button type="button" aria-label={`So sánh ${vehicle.model}`} title="So sánh" onClick={() => onCompare([vehicle.model])}><ArrowLeftRight size={18} /></button>
          {onFavorite && <button type="button" aria-label={saved ? `Bỏ lưu ${vehicle.model}` : `Lưu ${vehicle.model}`} aria-pressed={saved}
            title={saved ? 'Bỏ lưu' : 'Lưu xe'} onClick={() => onFavorite(vehicle.model, !saved)}><Heart size={18} fill={saved ? 'currentColor' : 'none'} /></button>}
          <button type="button" aria-label={`Xem chi tiết ${vehicle.model}`} title="Xem chi tiết" onClick={() => onModel(vehicle)}><Maximize2 size={18} /></button>
        </div>
      </div>

      <div className="lx-wrap lx-studio-summary" key={`${vehicle.model}-summary`}>
        <div>
          <p className="lx-studio-kicker">{vehicle.segment}</p>
          <h3 className="lx-studio-name">{vehicle.name}</h3>
        </div>
        <div className="lx-studio-buy">
          <div className="lx-studio-price">
            <span>{variant ? `Phiên bản ${variant.trim}` : 'Giá tham khảo'}</span>
            <strong aria-live="polite">{formatVehiclePrice(variant?.price_vnd ?? vehicle.list_price_vnd)}</strong>
          </div>
          <div className="lx-actions">
            <button type="button" className="lx-btn lx-btn--solid" onClick={() => onBooking('consultation', vehicle.model)}><MessageCircle size={16} /> Đặt lịch tư vấn</button>
            <button type="button" className="lx-btn" onClick={() => onBooking('test_drive', vehicle.model)}>Lái thử</button>
          </div>
        </div>
      </div>

      <div className="lx-wrap lx-studio-cards" key={`${vehicle.model}-cards`}>
        <article className="lx-studio-card">
          <h4><Gauge size={17} /> Vận hành</h4>
          <SpecList rows={[['Công suất', first(specs.power)], ['Dung lượng pin', first(specs.battery)],
            ['Quãng đường tối đa', formatRange(vehicle.range_km)]]} />
        </article>
        <article className="lx-studio-card">
          <h4><Layers size={17} /> Phiên bản</h4>
          {variants.length ? <div className="lx-studio-trims" role="radiogroup" aria-label={`Phiên bản ${vehicle.model}`}>
            {variants.map((item, index) => <button key={`${item.trim}-${item.price_vnd}`} type="button" role="radio"
              aria-checked={index === (trims[vehicle.model] ?? 0)} onClick={() => setTrims((old) => ({ ...old, [vehicle.model]: index }))}>
              <span>{item.trim}{item.configuration && item.configuration !== item.trim && <small>{item.configuration}</small>}</span>
              <strong>{formatVehiclePrice(item.price_vnd)}</strong>
            </button>)}
          </div> : <p className="lx-studio-empty">Giá theo phiên bản đang được cập nhật.</p>}
        </article>
        <article className="lx-studio-card">
          <h4><Users size={17} /> Không gian</h4>
          <SpecList rows={[['Số chỗ ngồi', vehicle.seats ? `${vehicle.seats} chỗ` : ''], ['Kích thước (mm)', first(specs.dimensions)],
            ['Phân khúc', vehicle.segment]]} />
        </article>
        <article className="lx-studio-card">
          <h4><BatteryCharging size={17} /> Sạc & an toàn</h4>
          <SpecList rows={[['Thời gian sạc', first(specs.charging)], ['An toàn', first(specs.safety)],
            ['Hỗ trợ lái', first(specs.driver_assistance)]]} />
          <button type="button" className="lx-link" onClick={() => onModel(vehicle)}>Toàn bộ thông số <ArrowRight size={14} /></button>
        </article>
      </div>
    </>}
  </section>;
}

function ExploreGroups({ catalog, onGroup }) {
  const vehicles = catalog.data || [];
  return <section id="phan-khuc" className="lx-section" aria-labelledby="lx-groups-title">
    <div className="lx-wrap">
      <div className="lx-head lx-reveal">
        <div><p className="lx-label">Khám phá VinFast</p><h2 id="lx-groups-title" className="lx-h2">Chọn phong cách<br />di chuyển của bạn</h2></div>
        <p className="lx-lead">Ba phân khúc, một tinh thần: thuần điện, thông minh và an toàn.</p>
      </div>
      <div className="lx-groups">
        {GROUPS.filter((group) => !group.hiddenOnHome).map((group, index) => {
          const names = group.models.map((model) => vehicles.find((item) => item.model === model)?.name || model);
          return <button key={group.id} type="button" className="lx-group lx-zoom lx-reveal" style={{ '--d': index }} onClick={() => onGroup(group.id)}>
            <div className="lx-media"><LuxImage src={group.image} alt="" sizes="(max-width: 900px) 100vw, 33vw" /></div>
            <div className="lx-group-copy">
              <span className="lx-group-index">0{index + 1}</span>
              <h3 className="lx-h3">{group.label}</h3>
              <p>{group.text}</p>
              <span className="lx-group-models">{names.join(' · ')}</span>
              <span className="lx-link">Khám phá <ArrowRight size={14} /></span>
            </div>
          </button>;
        })}
      </div>
    </div>
  </section>;
}

function Technology() {
  const [active, setActive] = useState(0);
  return <section id="cong-nghe" className="lx-dark lx-section lx-tech" aria-labelledby="lx-tech-title">
    <div className="lx-wrap">
      <div className="lx-head lx-reveal">
        <div><p className="lx-label">Công nghệ & đổi mới</p><h2 id="lx-tech-title" className="lx-h2">Thiết kế cho<br />tương lai điện</h2></div>
      </div>
      <div className="lx-tech-grid">
        <div className="lx-tech-visual lx-reveal">
          {TECHNOLOGY.map((entry, index) => <div key={entry.title} className="lx-tech-frame" data-active={index === active || undefined}>
            <LuxImage src={entry.image} alt="" sizes="(max-width: 900px) 100vw, 55vw" />
          </div>)}
          <span className="lx-tech-counter">{String(active + 1).padStart(2, '0')} / {String(TECHNOLOGY.length).padStart(2, '0')}</span>
        </div>
        <ol className="lx-tech-list">
          {TECHNOLOGY.map((entry, index) => <li key={entry.title} className="lx-reveal" style={{ '--d': index }}>
            <button type="button" aria-expanded={index === active} aria-controls={`lx-tech-${index}`}
              onClick={() => setActive(index)} onMouseEnter={() => setActive(index)}>
              <span>{String(index + 1).padStart(2, '0')}</span>{entry.title}
            </button>
            <div id={`lx-tech-${index}`} className="lx-tech-body" data-open={index === active || undefined}>
              <div><p>{entry.text}</p>
                {entry.href && <a className="lx-link" href={entry.href} target="_blank" rel="noreferrer">{entry.cta} <ArrowRight size={14} /></a>}</div>
            </div>
          </li>)}
        </ol>
      </div>
    </div>
  </section>;
}

function CompareTeaser({ catalog, onCompare }) {
  const vehicles = (catalog.data || []).filter((vehicle) => vehicle.model !== 'VF Wild');
  const [pair, setPair] = useState(['VF 6', 'VF 8']);
  const options = vehicles.map((vehicle) => vehicle.model);
  const pick = (slot, value) => setPair((old) => slot === 0 ? [value, old[1]] : [old[0], value]);
  const ready = pair.every((model) => options.includes(model)) && pair[0] !== pair[1];
  return <section id="so-sanh" className="lx-section lx-mist lx-compare-teaser" aria-labelledby="lx-compare-title">
    <div className="lx-wrap">
      <div className="lx-head lx-reveal">
        <div><p className="lx-label">So sánh mẫu xe</p><h2 id="lx-compare-title" className="lx-h2">Đặt cạnh nhau.<br />Chọn đúng xe.</h2></div>
        <p className="lx-lead">Chọn hai mẫu xe để đối chiếu giá, kích thước, pin và trang bị an toàn theo từng nhóm.</p>
      </div>
      <div className="lx-versus lx-reveal">
        {[0, 1].map((slot) => <div key={slot} className="lx-versus-side" data-side={slot}>
          <ModelStage model={options.includes(pair[slot]) ? pair[slot] : (options[slot] || 'VF 8')} light word={false} sizes="(max-width: 900px) 90vw, 40vw" />
          <label className="lx-field"><span>Mẫu xe {slot === 0 ? 'thứ nhất' : 'thứ hai'}</span>
            <select value={pair[slot]} onChange={(event) => pick(slot, event.target.value)} disabled={!options.length}>
              {options.map((model) => <option key={model} value={model} disabled={model === pair[1 - slot]}>{vehicles.find((v) => v.model === model)?.name || model}</option>)}
            </select>
          </label>
        </div>)}
        <span className="lx-versus-mark" aria-hidden="true">VS</span>
      </div>
      <div className="lx-actions lx-versus-cta">
        <button type="button" className="lx-btn lx-btn--solid" disabled={!ready} onClick={() => onCompare(pair)}>So sánh chi tiết <ArrowRight size={16} /></button>
      </div>
    </div>
  </section>;
}

function ShowroomInvite({ onShowrooms, onBooking, personal }) {
  const rooms = useLoad(() => publicApi.getPublicShowrooms(), 'public-showrooms');
  const count = rooms.data?.length;
  const cities = new Set((rooms.data || []).map((room) => room.city).filter(Boolean)).size;
  return <section className="lx-dark lx-invite" aria-labelledby="lx-invite-title">
    <div className="lx-invite-media"><LuxImage src="/vehicles/user/vf-lineup.jpg" fallback="/vehicles/user/vf6-lineup.webp" alt="Dàn xe VinFast tại showroom" /></div>
    <div className="lx-wrap lx-invite-copy">
      <div className="lx-reveal">
        <p className="lx-label">Showroom & tư vấn</p>
        <h2 id="lx-invite-title" className="lx-h1">Gặp chúng tôi.<br /><span className="lx-thin">Trải nghiệm thật.</span></h2>
        <p className="lx-lead">{count ? `${count} showroom${cities > 1 ? ` tại ${cities} tỉnh thành` : ''} sẵn sàng đón bạn lái thử và nhận tư vấn từ chuyên viên VinFast.`
          : 'Đặt lịch lái thử và nhận tư vấn trực tiếp từ chuyên viên VinFast tại showroom gần bạn.'}</p>
        <div className="lx-actions">
          <button type="button" className="lx-btn lx-btn--solid" onClick={onShowrooms}><MapPin size={16} /> Tìm showroom</button>
          <button type="button" className="lx-btn" onClick={onBooking}><CalendarDays size={16} /> Đặt lịch tư vấn</button>
        </div>
      </div>
      {personal}
    </div>
  </section>;
}

export function CustomerHome({ data, catalog, onNavigate, onBooking, onModel, onCompare, onExploreGroup, onFavorite }) {
  const [openedAt] = useState(Date.now);
  const upcoming = (data?.appointments || []).filter((item) =>
    ['pending', 'in_progress'].includes(item.status) && Date.parse(item.ends_at || item.starts_at) >= openedAt)
    .sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at))[0];
  const vehicles = catalog.data || [];
  const learn = (model) => {
    const vehicle = vehicles.find((item) => item.model === model);
    if (vehicle) onModel(vehicle);
    else document.getElementById('mau-xe')?.scrollIntoView({ block: 'start' });
  };
  const personal = (upcoming || data?.advisor_name || data?.assignment_pending || !!data?.favorites?.length) && <aside className="lx-personal lx-reveal" aria-label="VinFast của bạn">
    <p className="lx-label" data-plain>VinFast của bạn</p>
    {upcoming && <button type="button" onClick={() => onNavigate('appointments')}><CalendarDays size={17} />
      <span><strong>Lịch tiếp theo</strong>{upcoming.title} · {formatAppointment(upcoming.starts_at)}</span><ArrowRight size={15} /></button>}
    {data?.advisor_name && <button type="button" onClick={() => onNavigate('chat')}><MessageCircle size={17} />
      <span><strong>Tư vấn viên</strong>{data.advisor_name}{data.showroom ? ` · ${data.showroom}` : ''}</span><ArrowRight size={15} /></button>}
    {data?.assignment_pending && !data?.advisor_name && <p className="lx-personal-note">Đang chờ phân công tư vấn viên</p>}
    {!!data?.favorites?.length && <button type="button" onClick={() => onNavigate('favorites')}><Heart size={17} />
      <span><strong>Xe đã lưu</strong>{data.favorites.join(' · ')}</span><ArrowRight size={15} /></button>}
  </aside>;

  return <div className="lx-home" id="trang-chu">
    <HomeHero onExplore={() => onNavigate('vehicles')} onLearn={learn} />
    <ModelStudio catalog={catalog} favorites={data?.favorites} onFavorite={onFavorite} onModel={onModel} onCompare={onCompare} onBooking={onBooking} />
    <ExploreGroups catalog={catalog} onGroup={onExploreGroup} />
    <Technology />
    <CompareTeaser catalog={catalog} onCompare={onCompare} />
    <ShowroomInvite onShowrooms={() => onNavigate('showrooms')} onBooking={() => onBooking('consultation')} personal={personal} />
  </div>;
}
