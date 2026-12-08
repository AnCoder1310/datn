import { useState } from 'react';
import Image from 'next/image';
import { ArrowRight, ArrowUpRight, CarFront, Heart, Search, X } from 'lucide-react';
import { Modal } from '../common/Modal';
import './customerVehicleCatalog.css';

const currency = new Intl.NumberFormat('vi-VN', { style: 'currency', currency: 'VND' });
const number = new Intl.NumberFormat('vi-VN');
export const formatVehiclePrice = (value) => value == null ? 'Đang cập nhật' : currency.format(value);
export const carImage = (model) => `/vehicles/official/${model.toLowerCase().replaceAll(' ', '-')}.webp`;
const searchKey = (value) => value.toLowerCase().normalize('NFD').replace(/\p{Diacritic}|\s/gu, '').replaceAll('đ', 'd');
const pageSize = 6;
const prices = [
  ['Dưới 500 triệu', 0, 500_000_000], ['500 triệu – dưới 1 tỷ', 500_000_000, 1_000_000_000], ['Từ 1 tỷ', 1_000_000_000, Infinity],
];
const galleries = {
  'VF 3': ['/vehicles/user/vf3.png'],
  'VF 6': ['/vehicles/user/vf6-city.jpg', '/vehicles/official/vf-6-green.webp'],
  'VF 9': ['/vehicles/user/vf9-dark.jpg', '/vehicles/user/vf9.jpg'],
  'VF Wild': ['/vehicles/user/vf-wild-new.jpeg'],
};
const present = (values) => values?.length ? values.join(' / ') : '';
const rows = [
  ['Giá bán', (v) => formatVehiclePrice(v.list_price_vnd)],
  ['Kích thước', (v) => present(v.specs?.dimensions)],
  ['Công suất', (v) => present(v.specs?.power)],
  ['Dung lượng pin', (v) => present(v.specs?.battery)],
  ['Quãng đường tối đa', (v) => v.range_km == null ? '' : `${number.format(v.range_km)} km`],
  ['Thời gian sạc', (v) => present(v.specs?.charging)],
  ['Số chỗ ngồi', (v) => String(v.seats || '')],
  ['Tiện nghi', (v) => present(v.specs?.comfort)],
  ['An toàn · Số túi khí', (v) => present(v.specs?.safety)],
  ['Hỗ trợ lái', (v) => present(v.specs?.driver_assistance)],
];

export function CustomerVehicleImage({ src, alt, sizes, loading, fit = 'contain' }) {
  const [failed, setFailed] = useState(false);
  return failed ? <div className="cv-image-fallback" aria-label={alt} role="img"><CarFront size={32} /></div>
    : <Image src={src} alt={alt} fill sizes={sizes} loading={loading} style={{ objectFit: fit }} onError={() => setFailed(true)} />;
}

export function SaveVehicle({ model, saved, onFavorite }) {
  return <button className="cv-save" type="button" aria-pressed={saved} aria-label={`${saved ? 'Bỏ lưu' : 'Lưu'} ${model}`}
    onClick={() => onFavorite(model, !saved)}><Heart size={19} fill={saved ? 'currentColor' : 'none'} /></button>;
}

function VehicleComparison({ vehicles, onRemove, onClose }) {
  return <Modal isOpen onClose={onClose} title="So sánh dòng xe" maxWidth={1040}>
    {!vehicles.length ? <p className="cp-empty">Chọn các mẫu xe bạn muốn đối chiếu.</p> : <>
      <p className="cv-comparison-note">Các mục khác nhau được làm nổi bật. Số liệu có thể thay đổi theo phiên bản.</p>
      <div className="cv-comparison" tabIndex={0} role="region" aria-label="Bảng thông số so sánh">
        <table>
          <thead><tr><th scope="col">Thông tin</th>{vehicles.map((vehicle) => <th scope="col" key={vehicle.model}>
            <div className="cv-compare-photo"><CustomerVehicleImage src={carImage(vehicle.model)} alt="" sizes="180px" /></div>
            <span>{vehicle.name}</span>
            <button type="button" aria-label={`Bỏ ${vehicle.name} khỏi so sánh`} className="cv-remove" onClick={() => onRemove(vehicle.model)}><X size={16} /></button>
          </th>)}</tr></thead>
          <tbody>{rows.map(([label, get]) => {
            const values = vehicles.map(get);
            const differs = new Set(values.filter((value) => value && value !== 'Đang cập nhật')).size > 1;
            return <tr key={label} data-differs={differs || undefined}>
              <th scope="row">{label}</th>{vehicles.map((vehicle, index) => <td key={vehicle.model}>{values[index] || 'Đang cập nhật'}</td>)}
            </tr>;
          })}</tbody>
        </table>
      </div>
    </>}
  </Modal>;
}

export function CustomerVehicleCatalog({ catalog, savedOnly, favorites, onFavorite, onDetail, onExplore, onBooking }) {
  const [filters, setFilters] = useState({ query: '', segment: '', usage: '', price: '', sort: 'name' });
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState([]);
  const [compare, setCompare] = useState(false);
  const vehicles = catalog.data || [];
  const price = filters.price === '' ? null : prices[Number(filters.price)];
  const list = vehicles.filter((vehicle) => (!savedOnly || favorites.includes(vehicle.model))
    && (!filters.segment || vehicle.segment === filters.segment)
    && (!filters.usage || vehicle.usage === filters.usage)
    && (!price || (vehicle.list_price_vnd != null && vehicle.list_price_vnd >= price[1] && vehicle.list_price_vnd < price[2]))
    && searchKey(`${vehicle.model} ${vehicle.name} ${vehicle.segment}`).includes(searchKey(filters.query.trim())))
    .sort((a, b) => filters.sort === 'name' ? a.name.localeCompare(b.name, 'vi', { numeric: true })
      : (a.list_price_vnd == null) - (b.list_price_vnd == null)
        || (filters.sort === 'low' ? 1 : -1) * ((a.list_price_vnd || 0) - (b.list_price_vnd || 0)));
  const pages = Math.max(1, Math.ceil(list.length / pageSize));
  const current = Math.min(page, pages);
  const selection = selected.map((model) => vehicles.find((vehicle) => vehicle.model === model)).filter(Boolean);

  function filter(key, value) {
    setFilters((state) => ({ ...state, [key]: value }));
    setPage(1);
  }

  const remove = (model) => setSelected((old) => old.filter((item) => item !== model));
  return <section className="cv-catalog">
    <header className="cp-page-title"><h1>{savedOnly ? 'Xe quan tâm' : 'Khám phá xe VinFast'}</h1>
      <p>{savedOnly ? 'Xem lại các mẫu xe bạn đã lưu.' : 'Tìm và so sánh các mẫu xe theo nhu cầu của bạn.'}</p>
    </header>
    {!savedOnly && <div className="cv-filters">
      <label className="cp-search"><Search size={18} /><input aria-label="Tìm dòng xe" placeholder="Tên hoặc dòng xe" value={filters.query} onChange={(event) => filter('query', event.target.value)} /></label>
      <select aria-label="Phân khúc" value={filters.segment} onChange={(event) => filter('segment', event.target.value)}>
        <option value="">Mọi phân khúc</option>{[...new Set(vehicles.map((vehicle) => vehicle.segment))].map((segment) => <option key={segment}>{segment}</option>)}
      </select>
      <select aria-label="Khoảng giá" value={filters.price} onChange={(event) => filter('price', event.target.value)}>
        <option value="">Mọi mức giá</option>{prices.map(([label], index) => <option key={label} value={index}>{label}</option>)}
      </select>
      <select aria-label="Nhu cầu sử dụng" value={filters.usage} onChange={(event) => filter('usage', event.target.value)}>
        <option value="">Mọi nhu cầu</option>{[...new Set(vehicles.map((vehicle) => vehicle.usage))].map((usage) => <option key={usage}>{usage}</option>)}
      </select>
      <select aria-label="Sắp xếp xe" value={filters.sort} onChange={(event) => filter('sort', event.target.value)}>
        <option value="name">Tên xe</option><option value="low">Giá thấp đến cao</option><option value="high">Giá cao đến thấp</option>
      </select>
    </div>}
    {!savedOnly && <div className="cv-selection">
      <p role="status">{selection.length ? `${selection.length} xe đã chọn` : 'Chọn 2 hoặc 3 xe để so sánh.'}</p>
      <div>{selection.map((vehicle) => <button className="cp-secondary" type="button" key={vehicle.model}
        aria-label={`Bỏ chọn ${vehicle.model}`} onClick={() => remove(vehicle.model)}>{vehicle.model} <X size={15} /></button>)}</div>
      <button className="cp-primary" type="button" disabled={selection.length < 2} onClick={() => setCompare(true)}>So sánh ({selection.length}/3)</button>
    </div>}
    {catalog.isRefreshing && !catalog.data ? <div className="cv-skeleton" role="status">Đang tải danh mục xe…</div>
      : catalog.error ? <div className="cp-panel cp-empty" role="alert"><p>{catalog.error}</p><button className="cp-secondary" type="button" onClick={catalog.reload}>Thử lại</button></div>
      : list.length ? <div className="cp-vehicle-grid">{list.slice((current - 1) * pageSize, current * pageSize).map((vehicle) => {
        const checked = selected.includes(vehicle.model);
        return <article className="cp-panel cp-vehicle" key={vehicle.model}>
          <div className="cp-vehicle-image">
            <button type="button" className="cv-photo-button" aria-label={`Xem ${vehicle.name}`} onClick={() => onDetail(vehicle)}>
              <CustomerVehicleImage src={carImage(vehicle.model)} alt="" sizes="(max-width: 680px) 85vw, (max-width: 1050px) 44vw, 33vw" />
            </button>
            <SaveVehicle model={vehicle.model} saved={favorites.includes(vehicle.model)} onFavorite={onFavorite} />
          </div>
          <div className="cp-vehicle-copy">
            <p className="cp-eyebrow">{vehicle.segment}</p><h2>{vehicle.name}</h2>
            <strong>{formatVehiclePrice(vehicle.list_price_vnd)}</strong>
            <p>{vehicle.seats} chỗ{vehicle.range_km != null && ` · Tối đa ${number.format(vehicle.range_km)} km`}</p>
            <div className="cp-actions">
              <button className="cp-secondary" type="button" onClick={() => onDetail(vehicle)}>Xem chi tiết <ArrowUpRight size={16} /></button>
              {savedOnly ? <button type="button" className="cp-link" onClick={() => onBooking('consultation', vehicle.model)}>Đặt lịch tư vấn</button>
                : <label className="cp-check"><input type="checkbox" checked={checked}
                aria-label={`So sánh ${vehicle.model}`} disabled={selection.length >= 3 && !checked}
                onChange={(event) => event.target.checked ? setSelected((old) => [...old, vehicle.model]) : remove(vehicle.model)} /> So sánh</label>}
            </div>
          </div>
        </article>;
      })}</div> : <div className="cp-panel cp-empty"><CarFront size={28} /><p>{savedOnly ? 'Bạn chưa lưu mẫu xe nào.' : 'Chưa tìm thấy dòng xe phù hợp.'}</p>
        {savedOnly && <button className="cp-primary" type="button" onClick={onExplore}>Khám phá xe</button>}
      </div>}
    {pages > 1 && <nav className="cv-pagination" aria-label="Trang danh mục">
      <button type="button" className="cp-secondary" disabled={current === 1} onClick={() => setPage(current - 1)}>Trang trước</button>
      <span>Trang {current} / {pages}</span>
      <button type="button" className="cp-secondary" disabled={current === pages} onClick={() => setPage(current + 1)}>Trang sau</button>
    </nav>}
    {compare && <VehicleComparison vehicles={selection} onRemove={remove} onClose={() => setCompare(false)} />}
  </section>;
}

export function CustomerVehicleDetails({ detail, data, onClose, onDrive, onBooking, onFavorite, notice }) {
  return <Modal title={detail?.name} isOpen={!!detail} onClose={onClose} maxWidth={1100}>
    {detail && <VehicleDetailsContent key={detail.model} vehicle={detail} saved={data?.favorites?.includes(detail.model) || false}
      onDrive={onDrive} onConsult={(model) => { onClose(); onBooking('consultation', model); }} onFavorite={onFavorite} notice={notice} />}
  </Modal>;
}

function VehicleDetailsContent({ vehicle, saved, onDrive, onConsult, onFavorite, notice }) {
  const images = [carImage(vehicle.model), ...(galleries[vehicle.model] || [])];
  const [image, setImage] = useState(0);
  const [trim, setTrim] = useState(0);
  const variant = vehicle.variants?.[trim];
  return <div className="cv-detail">
    <div className="cv-studio">
      <span className="cv-studio-model" aria-hidden="true">{vehicle.model}</span>
      <CustomerVehicleImage key={images[image]} src={images[image]} alt={`${vehicle.name} · Ảnh ${image + 1}`} sizes="(max-width: 760px) 92vw, 1000px" />
      <SaveVehicle model={vehicle.model} saved={saved} onFavorite={onFavorite} />
    </div>
    {images.length > 1 && <div className="cv-gallery" aria-label="Ảnh ngoại thất">{images.map((src, index) =>
      <button className="cp-secondary" type="button" key={src} aria-pressed={index === image} onClick={() => setImage(index)}>Ảnh {index + 1}</button>)}</div>}
    <div className="cv-detail-summary">
      <div><p className="cp-eyebrow">{vehicle.segment}</p><h3>{vehicle.name}</h3></div>
      <div><p>Giá tham khảo</p><strong>{formatVehiclePrice(variant?.price_vnd ?? vehicle.list_price_vnd)}</strong></div>
      <div className="cp-actions">
        <button type="button" className="cp-primary" onClick={() => onDrive(vehicle.model)}>Đặt lịch lái thử <ArrowRight size={17} /></button>
        <button type="button" className="cp-secondary" onClick={() => onConsult(vehicle.model)}>Đăng ký tư vấn</button>
      </div>
    </div>
    {vehicle.variants?.length > 1 && <label className="cv-trim">Phiên bản và cấu hình
      <select value={trim} onChange={(event) => setTrim(Number(event.target.value))}>
        {vehicle.variants.map((item, index) => <option key={index} value={index}>{item.trim}{item.configuration !== item.trim ? ` · ${item.configuration}` : ''}</option>)}
      </select>
    </label>}
    <dl className="cv-detail-facts">{rows.slice(1).map(([label, get]) => <div key={label}><dt>{label}</dt><dd>{get(vehicle) || 'Đang cập nhật'}</dd></div>)}</dl>
    <p className="cv-comparison-note">Thông số áp dụng tùy phiên bản. Giá thực tế và trang bị cần đối chiếu với showroom.</p>
    <div className="cp-actions">
      {vehicle.spec_source?.startsWith('https://') && <a className="cp-link" href={vehicle.spec_source} target="_blank" rel="noreferrer">Nội thất, trang bị và công nghệ <ArrowUpRight size={16} /></a>}
      <a className="cp-link" href="https://vinfastauto.com/vn_vi/chinh-sach-bao-hanh-oto">Chính sách bảo hành <ArrowUpRight size={16} /></a>
    </div>
    {notice && <p role={notice.error ? 'alert' : 'status'}>{notice.text}</p>}
  </div>;
}
