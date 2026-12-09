// Editorial copy and imagery for the customer portal.
// Prices, specifications, seats and ranges always come from the catalog API; this file only
// holds presentation content (taglines, image paths and how models are grouped for browsing).

const currency = new Intl.NumberFormat('vi-VN', { style: 'currency', currency: 'VND' });
const number = new Intl.NumberFormat('vi-VN');

export const formatVehiclePrice = (value) => value == null ? 'Đang cập nhật' : currency.format(value);
export const formatRange = (value) => value == null ? null : `${number.format(value)} km`;
export const searchKey = (value) => value.toLowerCase().normalize('NFD').replace(/\p{Diacritic}|\s/gu, '').replaceAll('đ', 'd');
export const modelSlug = (model) => model.toLowerCase().replaceAll(' ', '-');
export const cutoutImage = (model) => `/vehicles/official/${modelSlug(model)}.webp`;

const MEDIA = {
  'VF 3': { scene: '/vehicles/user/vf3.png', gallery: ['/vehicles/user/vf3.png', '/vehicles/vf-3.jpg'] },
  'VF 5': { scene: null, gallery: ['/vehicles/vf-5.jpg'] },
  'VF 6': { scene: '/vehicles/user/vf6-lineup.webp', gallery: ['/vehicles/official/vf-6-green.webp', '/vehicles/user/vf6-lineup.webp', '/vehicles/vf-6.jpg'] },
  'VF 7': { scene: '/vehicles/VF7-13.jpg', gallery: ['/vehicles/VF7-13.jpg'] },
  'VF 8': { scene: '/vehicles/user/vf8-night.jpeg', gallery: ['/vehicles/user/vf8-night.jpeg', '/vehicles/vf-8.jpg', '/vehicles/user/vf8-vf9-city.jpeg'] },
  'VF 9': { scene: '/vehicles/user/vf9-dark.jpg', gallery: ['/vehicles/user/vf9-dark.jpg', '/vehicles/user/vf9.jpg', '/vehicles/vf-9.jpg'] },
  'VF Wild': { scene: null, gallery: ['/vehicles/vf-wild.jpg', '/vehicles/user/vf-wild-new.jpeg'] },
};

export const sceneImage = (model) => MEDIA[model]?.scene || null;
export const galleryImages = (model) => [cutoutImage(model), ...(MEDIA[model]?.gallery || [])];

export const TAGLINES = {
  'VF 3': { line: 'Nhỏ gọn. Cá tính. Thuần điện.', text: 'Mẫu SUV mini dành cho phố thị — dễ xoay trở, dễ đỗ và đủ cá tính để nổi bật trên mọi cung đường.' },
  'VF 5': { line: 'Linh hoạt cho mọi hành trình.', text: 'SUV đô thị năm chỗ cân bằng giữa không gian, công nghệ và chi phí vận hành cho gia đình trẻ.' },
  'VF 6': { line: 'Thông minh trong từng chi tiết.', text: 'SUV cỡ B với thiết kế tinh gọn, khoang cabin rộng rãi và trải nghiệm số hóa cho mỗi ngày.' },
  'VF 7': { line: 'Cảm hứng thể thao. Năng lượng thuần điện.', text: 'Đường nét khí động học, tư thế lái thể thao — dành cho người muốn cảm nhận từng khúc cua.' },
  'VF 8': { line: 'Chuẩn mực của SUV điện.', text: 'SUV cỡ D mạnh mẽ, yên tĩnh và đầy đủ hệ thống hỗ trợ lái cho những hành trình dài.' },
  'VF 9': { line: 'Đẳng cấp. Rộng mở. Tinh tế.', text: 'SUV điện cỡ lớn bảy chỗ — không gian hạng nhất cho gia đình và doanh nhân.' },
  'VF Wild': { line: 'Bán tải điện cho mọi địa hình.', text: 'Khả năng chở hàng và vận hành linh hoạt trong một thiết kế bán tải hoàn toàn mới.' },
};

export const GROUPS = [
  { id: 'urban', label: 'Xe đô thị', models: ['VF 3', 'VF 5'], image: '/vehicles/user/vf3.png',
    text: 'Gọn gàng, linh hoạt và tiết kiệm cho nhịp sống thành phố.' },
  { id: 'family', label: 'Xe gia đình', models: ['VF 6', 'VF 7'], image: '/vehicles/user/vf6-lineup.webp',
    text: 'Không gian rộng rãi và công nghệ an toàn cho cả nhà.' },
  { id: 'premium', label: 'Xe cao cấp', models: ['VF 8', 'VF 9'], image: '/vehicles/user/vf9-dark.jpg',
    text: 'Vận hành mạnh mẽ, tiện nghi hàng đầu cho hành trình dài.' },
  { id: 'pickup', label: 'Bán tải', models: ['VF Wild'], image: '/vehicles/vf-wild.jpg',
    text: 'Bán tải điện cho công việc và những chuyến đi xa.', hiddenOnHome: true },
];
export const groupOf = (model) => GROUPS.find((group) => group.models.includes(model));

export const HERO_SLIDES = [
  { model: 'VF 9', eyebrow: 'VinFast VF 9', title: ['VinFast', 'The future of mobility'], text: 'Khám phá chuẩn mực di chuyển mới.',
    photo: '/vehicles/user/vf9-dark.jpg', fallback: '/vehicles/user/vf9.jpg', alt: 'VinFast VF 9' },
  { model: 'VF 8', eyebrow: 'VinFast VF 8', title: ['Chuẩn mực', 'SUV điện'], text: 'Mạnh mẽ, yên tĩnh và luôn sẵn sàng cho hành trình dài.',
    photo: '/vehicles/user/vf8-night.jpeg', fallback: '/vehicles/vf-8.jpg', alt: 'VinFast VF 8 về đêm' },
  { model: 'VF 7', eyebrow: 'VinFast VF 7', title: ['Cảm hứng', 'thể thao'], text: 'Thiết kế khí động học cho người yêu cảm giác lái.',
    photo: '/vehicles/VF7-13.jpg', fallback: '/vehicles/vf-7-card.jpg', alt: 'VinFast VF 7 màu đỏ' },
  { model: 'VF 3', eyebrow: 'VinFast VF 3', title: ['Nhỏ gọn', 'cá tính'], text: 'SUV mini thuần điện cho nhịp sống đô thị.',
    photo: '/vehicles/user/vf3.png', fallback: '/vehicles/vf-3.jpg', alt: 'VinFast VF 3' },
];

export const FEATURED_MODELS = ['VF 3', 'VF 5', 'VF 6', 'VF 7', 'VF 8', 'VF 9'];

export const TECHNOLOGY = [
  { title: 'Công nghệ xe điện', text: 'Động cơ điện phản hồi tức thì, vận hành êm ái và không phát thải trên mọi hành trình.',
    image: '/vehicles/user/vf8-night.jpeg' },
  { title: 'Công nghệ pin', text: 'Pin dung lượng lớn, sạc nhanh qua hệ thống trạm sạc V-Green trên toàn quốc.',
    image: '/vehicles/user/vf6-lineup.webp', href: 'https://vgreen.net/vi/tram-sac-o-to', cta: 'Tìm trạm sạc' },
  { title: 'Hệ thống an toàn', text: 'Khung xe vững chắc, hệ thống túi khí và các tính năng hỗ trợ lái nâng cao (ADAS) theo từng phiên bản.',
    image: '/vehicles/user/vf9-dark.jpg' },
  { title: 'Công nghệ thông minh', text: 'Màn hình giải trí trung tâm, kết nối ứng dụng và cập nhật phần mềm từ xa.',
    image: '/vehicles/VF7-13.jpg' },
  { title: 'Trải nghiệm người dùng', text: 'Tư vấn cá nhân hóa, đặt lịch lái thử trực tuyến và chăm sóc khách hàng xuyên suốt.',
    image: '/vehicles/user/vf-lineup.jpg' },
];

export const WARRANTY_PDF = '/docs/Chính sách bảo hành ô tô _ VinFast.pdf';
export const WARRANTY_URL = 'https://vinfastauto.com/vn_vi/chinh-sach-bao-hanh-oto';

export const SPEC_ROWS = [
  ['price', 'Giá bán', (v) => formatVehiclePrice(v.list_price_vnd)],
  ['dimensions', 'Kích thước', (v) => present(v.specs?.dimensions)],
  ['seats', 'Số chỗ ngồi', (v) => v.seats ? `${v.seats} chỗ` : ''],
  ['power', 'Công suất', (v) => present(v.specs?.power)],
  ['battery', 'Dung lượng pin', (v) => present(v.specs?.battery)],
  ['range', 'Quãng đường tối đa', (v) => formatRange(v.range_km) || ''],
  ['charging', 'Thời gian sạc', (v) => present(v.specs?.charging)],
  ['comfort', 'Tiện nghi', (v) => present(v.specs?.comfort)],
  ['safety', 'An toàn · Số túi khí', (v) => present(v.specs?.safety)],
  ['assist', 'Hỗ trợ lái', (v) => present(v.specs?.driver_assistance)],
];
export const SPEC_GROUPS = [
  ['Giá & phân khúc', ['price']],
  ['Kích thước & không gian', ['dimensions', 'seats']],
  ['Vận hành & pin', ['power', 'battery', 'range', 'charging']],
  ['An toàn & tiện nghi', ['comfort', 'safety', 'assist']],
];
function present(values) { return values?.length ? values.join(' / ') : ''; }
export const specRow = (key) => SPEC_ROWS.find(([id]) => id === key);
