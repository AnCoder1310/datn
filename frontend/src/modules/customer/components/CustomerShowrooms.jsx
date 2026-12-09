import { useState } from 'react';
import { ArrowRight, ArrowUpRight, MapPin, Phone, Search } from 'lucide-react';
import { publicApi } from '../../../shared/api/publicApi';
import { useLoad } from '../../../shared/hooks/useLoad';
import { PageHero } from './PortalChrome';
import { searchKey } from './portalContent';

const addressOf = (room) => [...new Set([room.address, room.city].filter(Boolean))].join(', ');
const mapQuery = (room) => encodeURIComponent(`${room.name}, ${addressOf(room)}`);

export function CustomerShowrooms({ onBooking, onTestDrive }) {
  const rooms = useLoad(() => publicApi.getPublicShowrooms(), 'public-showrooms');
  const [query, setQuery] = useState('');
  const [city, setCity] = useState('');
  const [selectedId, setSelectedId] = useState(null);
  const list = rooms.data || [];
  const cities = [...new Set(list.map((room) => room.city).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'vi'));
  const matches = list.filter((room) => (!city || room.city === city)
    && searchKey([room.name, room.address, room.city].filter(Boolean).join(' ')).includes(searchKey(query.trim())));
  const selected = matches.find((room) => room.id === selectedId) || matches[0];

  return <>
    <PageHero eyebrow="Hệ thống showroom" title={['Showroom', 'VinFast']} image="/vehicles/user/vf6-lineup.webp" fallback="/vehicles/user/vf-lineup.jpg"
      alt="Dàn xe VinFast trước showroom" lead="Gặp chuyên viên tư vấn, lái thử và trải nghiệm trực tiếp các dòng xe điện VinFast." />
    <section className="lx-section-tight lx-showrooms" id="showroom">
      <div className="lx-wrap">
        <div className="lx-explore-bar">
          {cities.length > 1 && <div className="lx-tabs" role="group" aria-label="Khu vực">
            {[['', 'Tất cả khu vực'], ...cities.map((item) => [item, item])].map(([value, label]) =>
              <button key={value || 'all'} type="button" aria-pressed={city === value} onClick={() => setCity(value)}>{label}</button>)}
          </div>}
          <div className="lx-explore-count">
            <label className="lx-search lx-room-search"><Search size={18} />
              <input className="lx-input" aria-label="Tìm showroom theo khu vực" placeholder="Tên showroom, thành phố hoặc tỉnh" value={query} onChange={(event) => setQuery(event.target.value)} />
            </label>
            <p role="status">{rooms.data ? `${matches.length} showroom` : ''}</p>
          </div>
        </div>

        {rooms.isRefreshing && !rooms.data && <p className="lx-loader" role="status">Đang tải showroom</p>}
        {rooms.error && <p className="lx-notice" data-tone="error" role="alert">{rooms.error}<button type="button" onClick={rooms.reload}>Thử lại</button></p>}
        {rooms.status === 'ready' && !list.length && <div className="lx-state"><p className="lx-h3">Chưa có showroom đang hoạt động.</p></div>}
        {!!list.length && !matches.length && <div className="lx-state" role="status"><p>Chưa có showroom phù hợp với khu vực này.</p>
          <button type="button" className="lx-btn" onClick={() => { setQuery(''); setCity(''); }}>Xem tất cả showroom</button></div>}

        {!!matches.length && <div className="lx-rooms">
          <ol className="lx-room-list">
            {matches.map((room, index) => {
              const address = addressOf(room);
              return <li key={room.id} className="lx-room lx-reveal" data-active={room.id === selected?.id || undefined} style={{ '--d': Math.min(index, 4) }}>
                <button type="button" className="lx-room-select" onClick={() => setSelectedId(room.id)} aria-pressed={room.id === selected?.id}
                  aria-label={`Xem ${room.name} trên bản đồ`}>
                  <span className="lx-room-index">{String(index + 1).padStart(2, '0')}</span>
                </button>
                <div className="lx-room-copy">
                  <h3 className="lx-h3">{room.name}</h3>
                  <p><MapPin size={14} /> {address || 'Chưa cập nhật địa chỉ'}</p>
                  {room.phone && <a href={`tel:${room.phone.replace(/[^+\d]/g, '')}`}><Phone size={14} /> {room.phone}</a>}
                  <div className="lx-actions">
                    <button type="button" className="lx-btn lx-btn--solid lx-btn--sm" onClick={() => onBooking(room.id)}>Đặt lịch tư vấn <ArrowRight size={14} /></button>
                    <button type="button" className="lx-link" onClick={() => onTestDrive(room.id)}>Lái thử tại đây</button>
                    {address && <a className="lx-link" href={`https://www.google.com/maps/search/?api=1&query=${mapQuery(room)}`} target="_blank" rel="noreferrer">Chỉ đường <ArrowUpRight size={14} /></a>}
                  </div>
                </div>
              </li>;
            })}
          </ol>
          {selected && addressOf(selected) && <div className="lx-room-map">
            <iframe key={selected.id} title={`Bản đồ ${selected.name}`} loading="lazy" referrerPolicy="no-referrer-when-downgrade"
              src={`https://www.google.com/maps?q=${mapQuery(selected)}&output=embed`} />
            <div className="lx-room-map-caption"><strong>{selected.name}</strong><span>{addressOf(selected)}</span></div>
          </div>}
        </div>}
      </div>
    </section>
  </>;
}
