import { Fragment, useEffect, useRef, useState } from 'react';
import {
  ArrowRight, CalendarClock, Car, ChevronRight, GitCompare, MapPin, MessageCircle, Phone, Send, Sparkles, UserCheck, X, Zap,
} from 'lucide-react';
import { liveApi } from '../../../shared/api/liveApi';
import { customerPortalApi } from '../api/customerPortalApi';
import { useLiveEvent } from '../../../shared/realtime/useLiveEvent';
import { messageReceipt, useChatSignals } from '../../../shared/realtime/useChatSignals';
import { useLoad } from '../../../shared/hooks/useLoad';
import { Modal } from '../../../shared/components/common/Modal';
import { CustomerBooking } from './CustomerBooking';
import { CustomerHome } from './CustomerHome';
import { CustomerCompare, CustomerVehicleCatalog, CustomerVehicleDetails } from './CustomerVehicleCatalog';
import { CustomerShowrooms } from './CustomerShowrooms';
import { clock, dayLabel, formatAppointment } from './customerPortalDates';
import { AccountLayout, AccountOverview, PortalAppointments, PortalProfile } from './CustomerPortalViews';
import { cutoutImage, formatVehiclePrice, TAGLINES } from './portalContent';
import { PageTop, PortalFooter, PortalHeader, isAccountTab, useReveal } from './PortalChrome';
import './portalPages.css';

const HERO_TABS = new Set(['overview', 'vehicles', 'model', 'showrooms', 'account', 'appointments', 'favorites', 'profile']);
const QUICK_QUESTIONS = [
  'Tôi muốn đặt lịch lái thử.',
  'Cho tôi xin báo giá lăn bánh.',
  'Chính sách thuê pin hiện nay thế nào?',
  'Chi phí sạc pin mỗi tháng khoảng bao nhiêu?',
  'Xe nào phù hợp cho gia đình 5 người?',
];
const HOTLINE = { href: 'tel:1900232389', label: 'Gọi hotline 1900 23 23 89' };

/** The first catalogue model an advisor message talks about, so the thread can show its card. */
function mentionedVehicle(text, vehicles) {
  for (const vehicle of vehicles) {
    const pattern = new RegExp(`(^|[^\\p{L}\\d])${vehicle.model.replace(/\s+/g, '\\s?')}(?![\\p{L}\\d])`, 'iu');
    if (pattern.test(text)) return vehicle;
  }
  return null;
}

export function CustomerPortalChat({ currentUser, onLogout, onUpdateProfile, onChangePassword, notificationButton, target }) {
  const owner = currentUser.user_id;
  const summary = useLoad(() => customerPortalApi.getCustomerPortal(), owner);
  const catalog = useLoad(() => customerPortalApi.getCustomerVehicles(), owner);
  const threads = useLoad(() => liveApi.chatHome(), owner);
  const [nav, setNav] = useState({ tab: 'overview', id: null, target });
  const [booking, setBooking] = useState({ kind: 'test_drive' });
  const [compareList, setCompareList] = useState([]);
  const [cancel, setCancel] = useState(null);
  const [working, setWorking] = useState(false);
  const [notice, setNotice] = useState(null);
  const [threadQuery, setThreadQuery] = useState('');
  const [drafts, setDrafts] = useState({});
  const pendingMessages = useRef(new Map());
  const [focusComposer, setFocusComposer] = useState(0);
  const favoriteBusy = useRef(false);
  const root = useRef(null);
  useReveal(root);
  const sameTarget = nav.target === target;
  const tab = sameTarget ? nav.tab : target?.appointments ? 'appointments' : 'chat';
  const ids = threads.data?.conversation_ids || [];
  const data = summary.data;
  const vehicles = catalog.data || [];
  const requestedId = sameTarget ? nav.id : target?.conversationId;
  const id = ids.includes(requestedId) ? requestedId : requestedId && threads.isRefreshing ? null : ids[0];
  const unread = Object.values(threads.data?.unread || {}).reduce((total, value) => total + value, 0);
  const modelVehicle = tab === 'model' ? vehicles.find((vehicle) => vehicle.model === nav.model) : null;

  useLiveEvent(({ event_type }) => {
    if (['live.ready', 'lead.created', 'lead.transferred', 'chat.message', 'chat.receipt'].includes(event_type)) threads.reload();
    if (['live.ready', 'lead.created', 'lead.transferred', 'chat.message', 'agenda.changed', 'crm.changed'].includes(event_type)) summary.reload();
  });

  function navigate(value, options = {}) {
    setNotice(null);
    setNav({ tab: value, id: options.id ?? id, target, model: options.model, group: options.group });
    window.scrollTo({ top: 0, behavior: 'instant' });
  }

  const openModel = (vehicle) => navigate('model', { model: vehicle.model });

  function openCompare(models) {
    setCompareList((old) => [...new Set([...models, ...old])].slice(0, 3));
    navigate('compare');
  }

  function toggleCompare(model, add) {
    setCompareList((old) => add ? [...new Set([...old, model])].slice(0, 3) : old.filter((item) => item !== model));
  }

  function openBooking(kind, model, appointment, showroomId) {
    setBooking((previous) => ({ kind, model, appointment, showroomId, key: (previous.key || 0) + 1 }));
    navigate('booking');
  }

  async function favorite(model, save) {
    if (favoriteBusy.current) return;
    favoriteBusy.current = true;
    setNotice(null);
    try {
      await customerPortalApi.saveCustomerFavorite(model, save);
      summary.setData((old) => old && { ...old, favorites: save ? [...new Set([...old.favorites, model])] : old.favorites.filter((item) => item !== model) });
      summary.reload();
    } catch (error) {
      setNotice({ error: true, text: error.message });
    } finally {
      favoriteBusy.current = false;
    }
  }

  async function cancelAppointment() {
    if (working) return;
    setWorking(true);
    setNotice(null);
    try {
      if (cancel.can_withdraw) await customerPortalApi.withdrawCustomerRequest(cancel.id);
      else await customerPortalApi.cancelCustomerAppointment(cancel.id);
      setCancel(null);
      setNotice({ text: cancel.can_withdraw ? 'Đã rút yêu cầu.' : 'Đã hủy lịch hẹn.' });
    } catch (error) {
      setCancel(null);
      setNotice({ error: true, text: error.message });
    } finally {
      setWorking(false);
      summary.reload();
    }
  }

  const conversations = ids.map((cid, index) => ({
    id: cid, label: ids.length > 1 ? `Hội thoại ${index + 1}` : 'Hội thoại tư vấn',
    ...data?.conversations?.find((row) => row.id === cid),
  }));
  const needle = threadQuery.trim().toLocaleLowerCase('vi');
  const filtered = conversations.filter((row) => `${row.label} ${row.preview || ''} ${data?.advisor_name || ''}`.toLocaleLowerCase('vi').includes(needle));
  const favorites = data?.favorites || [];
  const loadingSummary = summary.isRefreshing && !data;

  let page;
  if (tab === 'overview') {
    page = <CustomerHome data={data} catalog={catalog} onNavigate={navigate} onBooking={openBooking}
      onModel={openModel} onCompare={openCompare} onFavorite={favorite} onExploreGroup={(group) => navigate('vehicles', { group })} />;
  } else if (tab === 'vehicles') {
    page = <CustomerVehicleCatalog key={nav.group || 'all'} initialGroup={nav.group} catalog={catalog} favorites={favorites} onFavorite={favorite}
      onDetail={openModel} compareList={compareList} onToggleCompare={toggleCompare} onCompare={() => navigate('compare')} onBooking={openBooking} />;
  } else if (tab === 'model') {
    page = <CustomerVehicleDetails vehicle={modelVehicle} catalog={catalog} saved={favorites.includes(nav.model)} onFavorite={favorite}
      onBack={() => navigate('vehicles')} onBooking={openBooking} onCompare={(model) => openCompare([model])} onModel={openModel} />;
  } else if (tab === 'compare') {
    page = <CustomerCompare catalog={catalog} selection={compareList} onChange={setCompareList} onDetail={openModel}
      onBooking={openBooking} onExplore={() => navigate('vehicles')} />;
  } else if (tab === 'showrooms') {
    page = <CustomerShowrooms onBooking={(roomId) => openBooking('consultation', null, null, roomId)} onTestDrive={(roomId) => openBooking('test_drive', null, null, roomId)} />;
  } else if (tab === 'booking') {
    page = <CustomerBooking key={booking.key} initial={booking} currentUser={currentUser} profile={data?.profile}
      models={catalog.data?.map(({ model }) => model)}
      advisorConversationId={data?.advisor_name ? id : undefined}
      onKind={(kind) => setBooking((previous) => ({ ...previous, kind, appointment: undefined, key: (previous.key || 0) + 1 }))}
      onDone={() => { summary.reload(); threads.reload(); }} onChat={(cid) => navigate('chat', { id: cid })} onAppointments={() => navigate('appointments')} />;
  } else if (isAccountTab(tab)) {
    page = <AccountLayout tab={tab} onNavigate={navigate} currentUser={currentUser} profile={data?.profile} onLogout={onLogout}>
      {loadingSummary && <p className="lx-loader" role="status">Đang tải dữ liệu của bạn</p>}
      {summary.error && !data && <p className="lx-notice" data-tone="error" role="alert">{summary.error}<button type="button" onClick={summary.reload}>Thử lại</button></p>}
      {tab === 'account' && data && <AccountOverview data={data} vehicles={vehicles} unread={unread} onNavigate={navigate}
        onModel={openModel} onBooking={openBooking} />}
      {tab === 'appointments' && data && <PortalAppointments appointments={data.appointments} requests={data.requests} advisor={data.advisor_name}
        target={sameTarget ? null : target}
        onEdit={(item) => openBooking(item.kind, null, item)} onCancel={setCancel} onWithdraw={setCancel}
        onChat={() => navigate('chat')} onBooking={openBooking} />}
      {tab === 'favorites' && <CustomerVehicleCatalog savedOnly catalog={catalog} favorites={favorites} onFavorite={favorite}
        onDetail={openModel} compareList={compareList} onToggleCompare={toggleCompare} onCompare={() => navigate('compare')}
        onExplore={() => navigate('vehicles')} onBooking={openBooking} />}
      {tab === 'profile' && data && <PortalProfile currentUser={currentUser} profile={data.profile}
        onSave={async (name, values) => { if (!name) throw new Error('Nhập họ và tên.'); await customerPortalApi.saveCustomerContact(values); await onUpdateProfile({ name }); summary.reload(); }}
        onAvatar={async (file) => { await customerPortalApi.saveCustomerAvatar(file); summary.reload(); }}
        onPassword={onChangePassword} />}
    </AccountLayout>;
  } else if (tab === 'chat') {
    page = <>
      <PageTop eyebrow="Tư vấn trực tuyến" title="Hội thoại" lead="Trao đổi với tư vấn viên VinFast phụ trách hồ sơ của bạn." />
      <section className="lx-chat-page">
        <div className="lx-wrap">
          {threads.error && <p className="lx-notice" data-tone="error" role="alert">{threads.error}<button type="button" onClick={threads.reload}>Thử lại</button></p>}
          {threads.isRefreshing && !threads.data && <p className="lx-loader" role="status">Đang tải hội thoại</p>}
          {threads.status === 'ready' && !id && <div className="lx-chat-empty">
            <div className="lx-chat-empty-copy">
              <span className="lx-chat-empty-icon" aria-hidden="true"><MessageCircle size={26} /></span>
              <p className="lx-label">Bắt đầu trao đổi</p>
              <h2 className="lx-h2">Kết nối với<br />tư vấn viên VinFast</h2>
              <p className="lx-lead">Gửi yêu cầu tư vấn để được phân công chuyên viên phụ trách. Cuộc hội thoại sẽ xuất hiện tại đây.</p>
              <div className="lx-actions">
                <button className="lx-btn lx-btn--solid" type="button" onClick={() => openBooking('consultation')}>Yêu cầu tư vấn <ArrowRight size={16} /></button>
                <button className="lx-btn" type="button" onClick={() => openBooking('test_drive')}>Đặt lịch lái thử</button>
              </div>
            </div>
            <ol className="lx-chat-steps" aria-label="Các bước">
              <li><span><CalendarClock size={20} /></span><div><strong>Gửi yêu cầu tư vấn</strong><p>Chọn showroom và thời gian phù hợp với bạn.</p></div></li>
              <li><span><UserCheck size={20} /></span><div><strong>Nhận tư vấn viên phụ trách</strong><p>Showroom phân công một chuyên viên theo dõi hồ sơ của bạn.</p></div></li>
              <li><span><MessageCircle size={20} /></span><div><strong>Trò chuyện trực tiếp</strong><p>Hỏi giá lăn bánh, chính sách pin, lịch lái thử ngay tại đây.</p></div></li>
            </ol>
          </div>}
          {id && <div className="lx-chat">
            <aside className="lx-chat-side" aria-label="Hỗ trợ nhanh">
              {ids.length > 1 && <div className="lx-inbox" role="group" aria-label="Danh sách hội thoại">
                <p className="lx-chat-side-title">Hộp thư</p>
                <input className="lx-input" aria-label="Tìm hội thoại" placeholder="Tìm hội thoại" value={threadQuery} onChange={(event) => setThreadQuery(event.target.value)} />
                {filtered.map((row) => <button type="button" key={row.id} aria-pressed={row.id === id} onClick={() => navigate('chat', { id: row.id })}>
                  <strong>{row.label}</strong><span>{row.preview || 'Chưa có tin nhắn'}</span>
                  {row.sent_at && <small>{formatAppointment(row.sent_at)}</small>}
                  {threads.data?.unread?.[row.id] > 0 && <em className="lx-inbox-unread">{threads.data.unread[row.id]} tin mới</em>}
                </button>)}
                {!filtered.length && <p className="lx-muted lx-small">Chưa tìm thấy hội thoại.</p>}
              </div>}
              <div className="lx-chat-questions">
                <p className="lx-chat-side-title"><Zap size={13} aria-hidden="true" /> Câu hỏi gợi ý</p>
                <ul>
                  {QUICK_QUESTIONS.map((text) => <li key={text}><button type="button" onClick={() => {
                    setDrafts((current) => ({ ...current, [id]: text }));
                    setFocusComposer((count) => count + 1);
                  }}><span>{text}</span><ArrowRight size={15} aria-hidden="true" /></button></li>)}
                </ul>
              </div>
              <a className="lx-chat-help" href={HOTLINE.href} aria-label={HOTLINE.label}>
                <span className="lx-chat-help-icon" aria-hidden="true"><Phone size={18} /></span>
                <span><strong>Cần hỗ trợ gấp?</strong><small>Hotline 1900 23 23 89</small></span>
                <ChevronRight size={16} aria-hidden="true" />
              </a>
              <button type="button" className="lx-chat-explore" onClick={() => navigate('vehicles')}>
                <span className="lx-chat-explore-kicker">Bộ sưu tập</span>
                <strong>Khám phá<br />dòng xe VinFast</strong>
                <span className="lx-chat-explore-link">Xem chi tiết <ArrowRight size={14} aria-hidden="true" /></span>
                <img src={cutoutImage('VF 8')} alt="" loading="lazy" />
              </button>
            </aside>
            <div className="lx-chat-box">
              <header className="lx-chat-header">
                <span className="lx-avatar lx-avatar--advisor">{data?.advisor_name?.slice(0, 1).toUpperCase() || 'V'}</span>
                <div>
                  <h2>{data?.advisor_name || 'Tư vấn viên VinFast'}</h2>
                  <p className="lx-chat-status" data-assigned={Boolean(data?.advisor_name) || undefined}>
                    {data?.advisor_name ? 'Tư vấn viên phụ trách' : 'Đang chờ phân công'}
                    {data?.showroom && <span><MapPin size={12} aria-hidden="true" /> {data.showroom}</span>}
                  </p>
                </div>
                <a className="lx-chat-icon" href={HOTLINE.href} aria-label={HOTLINE.label}><Phone size={17} /></a>
                <button type="button" className="lx-btn lx-btn--solid lx-chat-cta" onClick={() => openBooking('test_drive')}>
                  <Car size={16} aria-hidden="true" /><span>Đặt lịch lái thử</span></button>
              </header>
              <Thread key={id} id={id} advisor={data?.advisor_name} draft={drafts[id] || ''} pendingMessages={pendingMessages} focusSignal={focusComposer} showroom={data?.showroom}
                vehicles={vehicles} onModel={openModel}
                actions={[
                  { label: 'Xem các dòng xe', icon: Sparkles, onClick: () => navigate('vehicles') },
                  { label: 'So sánh xe', icon: GitCompare, onClick: () => navigate('compare') },
                  { label: 'Đặt lịch tư vấn', icon: CalendarClock, onClick: () => openBooking('consultation') },
                  { label: 'Tìm showroom', icon: MapPin, onClick: () => navigate('showrooms') },
                ]}
                onDraft={(value) => setDrafts((current) => ({ ...current, [id]: value }))}
                onSent={(value) => setDrafts((current) => current[id]?.trim() === value ? { ...current, [id]: '' } : current)} />
            </div>
          </div>}
        </div>
      </section>
    </>;
  }

  return <div ref={root} className="lx customer-live-portal" data-tab={tab}>
    <PortalHeader tab={tab} onNavigate={navigate} onModel={openModel} vehicles={vehicles} notificationButton={notificationButton}
      unread={unread} name={currentUser.display_name} username={currentUser.username} avatarVersion={data?.profile?.avatar_version}
      onLogout={onLogout} overHero={HERO_TABS.has(tab)} />
    <main id="lx-content" className="lx-main" key={`${tab}:${nav.model || ''}`}>{page}</main>
    <PortalFooter onNavigate={navigate} advisorName={data?.advisor_name} />
    {(notice || (summary.error && data)) && <div className={`lx-toast${notice?.error || !notice ? ' lx-toast--error' : ''}`} role={notice?.error || !notice ? 'alert' : 'status'}>
      <span>{notice ? notice.text : summary.error}</span>
      {!notice && <button type="button" className="lx-link" onClick={summary.reload}>Thử lại</button>}
      {notice && <button type="button" className="lx-icon-btn" aria-label="Đóng thông báo" onClick={() => setNotice(null)}><X size={16} /></button>}
    </div>}
    <Modal isOpen={Boolean(cancel)} onClose={() => { if (!working) setCancel(null); }} title={cancel?.can_withdraw ? 'Rút yêu cầu' : 'Hủy lịch hẹn'}>
      {cancel && <div className="lx-dialog-copy">
        <p>{cancel.can_withdraw ? 'Yêu cầu sẽ ngừng được xử lý và vẫn hiển thị trong lịch sử.'
          : `Bạn muốn hủy lịch ${cancel.title} vào ${formatAppointment(cancel.starts_at)}?`}</p>
        <div className="lx-actions"><button className="lx-btn lx-btn--accent" type="button" onClick={cancelAppointment} disabled={working}>
          {working ? 'Đang xử lý…' : cancel.can_withdraw ? 'Xác nhận rút yêu cầu' : 'Xác nhận hủy lịch'}</button>
          <button className="lx-btn" type="button" onClick={() => setCancel(null)} disabled={working}>{cancel.can_withdraw ? 'Giữ yêu cầu' : 'Giữ lịch'}</button></div>
      </div>}
    </Modal>
  </div>;
}

function Thread({ id, advisor, showroom, draft, onDraft, onSent, pendingMessages, focusSignal, vehicles, onModel, actions }) {
  const [messages, setMessages] = useState([]);
  const [before, setBefore] = useState(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [pageBusy, setPageBusy] = useState(null);
  const [checkedGaps, setCheckedGaps] = useState([]);
  const pages = useRef(new Set());
  const disposed = useRef(false);
  const recent = messages.findLast((item) => item.sender_role === 'sales')?.seq;
  const signals = useChatSignals(id, recent, true);
  const list = useRef(null);
  const nearBottom = useRef(true);
  const input = useRef(null);
  useEffect(() => { if (focusSignal) input.current?.focus(); }, [focusSignal]);
  useEffect(() => {
    if (list.current && nearBottom.current) list.current.scrollTop = list.current.scrollHeight;
  }, [messages]);
  useEffect(() => {
    const node = input.current;
    if (!node) return;
    node.style.height = 'auto';
    node.style.height = `${Math.min(node.scrollHeight, 160)}px`;
  }, [draft]);

  async function load(cursor, gapStart) {
    if (cursor && pages.current.has(cursor)) return;
    if (cursor) {
      pages.current.add(cursor);
      setPageBusy(cursor);
    }
    try {
      const page = await liveApi.messages(id, cursor);
      if (disposed.current) return;
      setMessages((previous) => [...new Map([...previous, ...page.messages].map((item) => [item.id, item])).values()].sort((a, b) => a.seq - b.seq));
      if (!gapStart) setBefore((previous) => cursor || previous === null ? page.next_before_seq ?? 0 : previous);
      if (gapStart && !page.messages.some((item) => item.seq > gapStart)) {
        setCheckedGaps((previous) => [...previous, cursor]);
      }
      setError('');
    } catch (failure) {
      if (!disposed.current) setError(failure.message);
    } finally {
      if (cursor) pages.current.delete(cursor);
      if (!disposed.current) {
        setLoading(false);
        if (cursor) setPageBusy((previous) => previous === cursor ? null : previous);
      }
    }
  }

  const loadRef = useRef(load);
  useEffect(() => { loadRef.current = load; });
  useEffect(() => {
    disposed.current = false;
    void loadRef.current();
    return () => { disposed.current = true; };
  }, []);

  useLiveEvent((event) => {
    if (event.event_type === 'live.ready' || (event.event_type === 'chat.message' && event.entity_id === id)) void load();
  });

  async function send(event) {
    event.preventDefault();
    const content = draft.trim();
    const previous = pendingMessages.current.get(id);
    if (!content || previous?.busy) return;
    const requestId = previous?.content === content ? previous.id : crypto.randomUUID();
    pendingMessages.current.set(id, { id: requestId, content, busy: true });
    setSending(true);
    setError('');
    signals.sendTyping('');
    try {
      const item = await liveApi.send(id, content, requestId);
      pendingMessages.current.delete(id);
      onSent(content);
      if (disposed.current) return;
      nearBottom.current = true;
      setMessages((previous) => [...new Map([...previous, item].map((message) => [message.id, message])).values()].sort((a, b) => a.seq - b.seq));
    } catch (failure) {
      setError(failure.message || 'Chưa gửi được. Nội dung đã được giữ lại để thử lại.');
    } finally {
      if (pendingMessages.current.has(id)) pendingMessages.current.get(id).busy = false;
      setSending(false);
    }
  }

  return <div className="lx-thread">
    {loading && <p className="lx-loader lx-thread-state" role="status">Đang tải tin nhắn</p>}
    {error && <p className="lx-notice lx-thread-state" data-tone="error" role="alert">{error}<button type="button" onClick={() => void load()}>Tải lại hội thoại</button></p>}
    <ol ref={list} className="lx-messages customer-live-messages" aria-label="Tin nhắn" onScroll={(event) => { const node = event.currentTarget; nearBottom.current = node.scrollHeight - node.scrollTop - node.clientHeight < 90; }}>
      {before > 0 && <li className="lx-messages-more"><button type="button" className="lx-link" disabled={pageBusy === before} onClick={() => void load(before)}>Tải tin nhắn cũ hơn</button></li>}
      {!loading && before === 0 && <li className="lx-thread-intro">
        <span className="lx-avatar lx-avatar--advisor" aria-hidden="true">{advisor?.slice(0, 1).toUpperCase() || 'V'}</span>
        <strong>{advisor || 'Tư vấn viên VinFast'}</strong>
        {showroom && <small>{showroom}</small>}
        <p>{messages.length ? 'Đây là đầu cuộc trò chuyện của bạn. Tin nhắn được lưu trong tài khoản để bạn xem lại bất cứ lúc nào.'
          : 'Hãy gửi lời chào hoặc chọn một câu hỏi gợi ý để bắt đầu trao đổi.'}</p>
      </li>}
      {messages.map((item, index) => <Fragment key={item.id}>
        {index > 0 && item.seq > messages[index - 1].seq + 1 && !checkedGaps.includes(item.seq) && (
          <li className="lx-messages-more"><button type="button" className="lx-link" disabled={pageBusy === item.seq} onClick={() => void load(item.seq, messages[index - 1].seq)}>
            Tải thêm tin nhắn ở đoạn này
          </button></li>
        )}
        {(index === 0 || dayLabel(item.sent_at) !== dayLabel(messages[index - 1].sent_at)) && (
          <li className="lx-day" aria-hidden="true"><span>{dayLabel(item.sent_at)}</span></li>
        )}
        <li data-own={item.sender_role === 'customer'}>
          {item.sender_role !== 'customer' && <span className="lx-avatar lx-avatar--advisor lx-msg-avatar" aria-hidden="true">{advisor?.slice(0, 1).toUpperCase() || 'V'}</span>}
          <div className="lx-msg">
            <p>{item.content}</p>
            {item.sender_role !== 'customer' && <VehicleMention vehicle={mentionedVehicle(item.content, vehicles)} onModel={onModel} />}
            <small>{item.sender_role === 'customer' ? 'Bạn' : advisor || 'Tư vấn viên'} · {clock.format(new Date(item.sent_at))}
              {item.sender_role === 'customer' && <span className="lx-receipt"> · {messageReceipt(signals.receipt?.peer, item.seq)}</span>}</small>
          </div>
        </li>
      </Fragment>)}
    </ol>
    {signals.typing && <p className="lx-typing" role="status"><span /><span /><span /> Tư vấn viên đang soạn tin…</p>}
    <div className="lx-composer-wrap">
      <div className="lx-quick" role="group" aria-label="Thao tác nhanh">
        {actions.map(({ label, icon: Icon, onClick }) => <button type="button" key={label} onClick={onClick}><Icon size={15} aria-hidden="true" />{label}</button>)}
      </div>
      <form onSubmit={send} className="lx-composer">
        <textarea ref={input} aria-label="Tin nhắn" placeholder="Nhập tin nhắn cho tư vấn viên…" aria-describedby={`lx-hint-${id}`} value={draft} maxLength={4000} rows={1}
          onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); event.currentTarget.form.requestSubmit(); } }}
          onChange={(event) => { onDraft(event.target.value); signals.sendTyping(event.target.value); }} />
        <button className="lx-send" type="submit" disabled={!draft.trim() || sending} aria-label={sending ? 'Đang gửi' : 'Gửi tin'}><Send size={18} /></button>
      </form>
      <p className="lx-composer-hint" id={`lx-hint-${id}`}>Enter để gửi · Shift + Enter để xuống dòng</p>
    </div>
  </div>;
}

function VehicleMention({ vehicle, onModel }) {
  if (!vehicle) return null;
  const price = vehicle.list_price_vnd ?? vehicle.variants?.[0]?.price_vnd;
  return <button type="button" className="lx-msg-car" onClick={() => onModel(vehicle)} aria-label={`Xem chi tiết ${vehicle.name || vehicle.model}`}>
    <img src={cutoutImage(vehicle.model)} alt="" loading="lazy" />
    <span>
      <strong>{vehicle.name || vehicle.model}</strong>
      {TAGLINES[vehicle.model]?.line && <em>{TAGLINES[vehicle.model].line}</em>}
      {price != null && <small>Giá từ {formatVehiclePrice(price)}</small>}
      <b>Xem chi tiết <ArrowRight size={14} aria-hidden="true" /></b>
    </span>
  </button>;
}
