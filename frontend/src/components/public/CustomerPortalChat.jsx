import { Fragment, useEffect, useRef, useState } from 'react';
import { MapPin, MessageCircle, Send, UserRound } from 'lucide-react';
import { liveApi } from '../../api/liveApi';
import { salesCopilotApi } from '../../api/salesCopilotApi';
import { useLiveEvent } from '../../realtime/useLiveEvent';
import { messageReceipt, useChatSignals } from '../../realtime/useChatSignals';
import { useLoad } from '../../hooks/useLoad';
import { Modal } from '../common/Modal';
import { CustomerBooking } from './CustomerBooking';
import { CustomerHome, CustomerPortalHeader } from './CustomerHome';
import { CustomerVehicleCatalog, CustomerVehicleDetails } from './CustomerVehicleCatalog';
import { clock, formatAppointment } from './customerPortalDates';
import { PortalAppointments, PortalProfile } from './CustomerPortalViews';
import './customerPortalChat.css';

export function CustomerPortalChat({ currentUser, onLogout, onUpdateProfile, onChangePassword, notificationButton, target }) {
  const owner = currentUser.user_id;
  const summary = useLoad(() => salesCopilotApi.getCustomerPortal(), owner);
  const catalog = useLoad(() => salesCopilotApi.getCustomerVehicles(), owner);
  const [detail, setDetail] = useState(null);
  const threads = useLoad(() => liveApi.chatHome(), owner);
  const [nav, setNav] = useState({ tab: 'overview', id: null, target });
  const [booking, setBooking] = useState({ kind: 'test_drive' });
  const [cancel, setCancel] = useState(null);
  const [working, setWorking] = useState(false);
  const [notice, setNotice] = useState(null);
  const [threadQuery, setThreadQuery] = useState('');
  const [drafts, setDrafts] = useState({});
  const pendingMessages = useRef(new Map());
  const favoriteBusy = useRef(false);
  const sameTarget = nav.target === target;
  const tab = sameTarget ? nav.tab : target?.appointments ? 'appointments' : 'chat';
  const ids = threads.data?.conversation_ids || [];
  const data = summary.data;
  const requestedId = sameTarget ? nav.id : target?.conversationId;
  const id = ids.includes(requestedId) ? requestedId : requestedId && threads.isRefreshing ? null : ids[0];
  const unread = Object.values(threads.data?.unread || {}).reduce((total, value) => total + value, 0);

  useLiveEvent(({ event_type }) => {
    if (['live.ready', 'lead.created', 'lead.transferred', 'chat.message', 'chat.receipt'].includes(event_type)) threads.reload();
    if (['live.ready', 'lead.created', 'lead.transferred', 'chat.message', 'agenda.changed', 'crm.changed'].includes(event_type)) summary.reload();
  });

  useEffect(() => {
    if (tab === 'overview' && nav.section) {
      document.getElementById(nav.section)?.scrollIntoView({ block: 'start' });
    }
  }, [tab, nav]);

  function showHomeSection(section, model) {
    setNotice(null);
    setNav((previous) => ({ tab: 'overview', id, target, section, model,
      driveKey: model ? (previous.driveKey || 0) + 1 : previous.driveKey }));
  }

  function navigate(value, conversationId = id) {
    setNotice(null);
    setNav({ tab: value, id: conversationId, target });
    if (value !== tab) window.scrollTo({ top: 0, behavior: 'instant' });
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
      await salesCopilotApi.saveCustomerFavorite(model, save);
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
      if (cancel.can_withdraw) await salesCopilotApi.withdrawCustomerRequest(cancel.id);
      else await salesCopilotApi.cancelCustomerAppointment(cancel.id);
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

  return <div className="customer-live-portal vh-portal">
    <CustomerPortalHeader tab={tab} onNavigate={navigate} onSection={showHomeSection} onLogout={onLogout}
      notificationButton={notificationButton} unread={unread} vehicles={catalog.data || []}
      onDetail={setDetail} name={currentUser.display_name} avatarVersion={data?.profile?.avatar_version} />
    {tab === 'overview' ? <CustomerHome key={nav.driveKey} currentUser={currentUser} data={data}
      catalog={catalog} onNavigate={navigate} onBooking={openBooking} onDetail={setDetail} onFavorite={favorite}
      requestedModel={nav.model} onBookingDone={() => { summary.reload(); threads.reload(); }} />
      : <div className="vh-portal-content">
    <main className="cp-main">
      {summary.isRefreshing && !data && <p role="status">Đang tải dữ liệu của bạn…</p>}
      {summary.error && <p className="cp-error" role="alert">{summary.error} <button className="cp-link" type="button" onClick={summary.reload}>Thử lại</button></p>}
      {notice && <p className={notice.error ? 'cp-error' : 'cp-summary'} role={notice.error ? 'alert' : 'status'}>{notice.text}</p>}
      {(tab === 'vehicles' || tab === 'favorites') && <CustomerVehicleCatalog key={tab} savedOnly={tab === 'favorites'}
        catalog={catalog} favorites={data?.favorites || []} onFavorite={favorite} onDetail={setDetail}
        onExplore={() => navigate('vehicles')} onBooking={openBooking} />}
      {tab === 'booking' && <CustomerBooking key={booking.key} initial={booking} currentUser={currentUser} profile={data?.profile}
        models={catalog.data?.map(({ model }) => model)}
        advisorConversationId={data?.advisor_name ? id : undefined}
        onDone={() => { summary.reload(); threads.reload(); }} onChat={(cid) => navigate('chat', cid)} onAppointments={() => navigate('appointments')} />}
      {tab === 'appointments' && data && <PortalAppointments appointments={data.appointments} requests={data.requests} advisor={data.advisor_name}
        target={sameTarget ? null : target}
        onEdit={(item) => openBooking(item.kind, null, item)} onCancel={setCancel} onWithdraw={setCancel}
        onChat={() => navigate('chat')} onBooking={openBooking} />}
      {tab === 'profile' && data && <PortalProfile currentUser={currentUser} profile={data.profile}
        onSave={async (name, values) => { if (!name) throw new Error('Nhập họ và tên.'); await salesCopilotApi.saveCustomerContact(values); await onUpdateProfile({ name }); summary.reload(); }}
        onAvatar={async (file) => { await salesCopilotApi.saveCustomerAvatar(file); summary.reload(); }}
        onPassword={onChangePassword} />}
      {tab === 'chat' && <section>
        <div className="cp-page-title"><h1>Hội thoại</h1><p>Trao đổi với tư vấn viên VinFast phụ trách hồ sơ của bạn.</p></div>
        {threads.error && <p className="cp-error" role="alert">{threads.error} <button className="cp-link" type="button" onClick={threads.reload}>Thử lại</button></p>}
        {threads.isRefreshing && !threads.data && <p role="status">Đang tải hội thoại…</p>}
        {threads.status === 'ready' && !id && <div className="cp-panel cp-empty"><MessageCircle size={28} /><h2>Bắt đầu trao đổi</h2>
          <p>Gửi yêu cầu để được kết nối với tư vấn viên VinFast.</p><button className="cp-primary" type="button" onClick={() => openBooking('consultation')}>Yêu cầu tư vấn</button></div>}
        {id && <div className="cp-panel cp-chat-layout">
          <aside className="cp-inbox" aria-label="Danh sách hội thoại">
            <h2>Hộp thư</h2>
            {ids.length > 1 && <input aria-label="Tìm hội thoại" placeholder="Tìm hội thoại" value={threadQuery} onChange={(event) => setThreadQuery(event.target.value)} />}
            {filtered.map((row) => <button type="button" key={row.id} aria-pressed={row.id === id} onClick={() => navigate('chat', row.id)}>
              <strong>{row.label}</strong><span>{row.preview || 'Chưa có tin nhắn'}</span>
              {row.sent_at && <small>{formatAppointment(row.sent_at)}</small>}
              {threads.data?.unread?.[row.id] > 0 && <span className="cp-unread">{threads.data.unread[row.id]} tin mới</span>}
            </button>)}
            {!filtered.length && <p>Chưa tìm thấy hội thoại.</p>}
          </aside>
          <div className="cp-chat-box">
            <header className="cp-chat-header"><span className="cp-avatar">{data?.advisor_name?.slice(0, 1).toUpperCase() || <UserRound size={18} />}</span>
              <div><h2>{data?.advisor_name || 'Tư vấn viên VinFast'}</h2>
                {data?.showroom ? <span className="cp-meta"><MapPin size={14} />{data.showroom}</span> : <span>{data?.advisor_name ? 'Tư vấn viên phụ trách' : 'Đang chờ phân công'}</span>}</div>
            </header>
            <Thread key={id} id={id} draft={drafts[id] || ''} pendingMessages={pendingMessages}
              onDraft={(value) => setDrafts((current) => ({ ...current, [id]: value }))}
              onSent={(value) => setDrafts((current) => current[id]?.trim() === value ? { ...current, [id]: '' } : current)} />
          </div>
        </div>}
      </section>}
    </main>
    </div>}
    <CustomerVehicleDetails detail={detail} data={data} onClose={() => setDetail(null)}
      onDrive={(model) => { setDetail(null); showHomeSection('lai-thu', model); }} onBooking={openBooking}
      onFavorite={favorite} notice={notice} />
    <Modal isOpen={Boolean(cancel)} onClose={() => { if (!working) setCancel(null); }} title={cancel?.can_withdraw ? 'Rút yêu cầu' : 'Hủy lịch hẹn'}>
      {cancel && <div className="cp-details">
        <p>{cancel.can_withdraw ? 'Yêu cầu sẽ ngừng được xử lý và vẫn hiển thị trong lịch sử.'
          : `Bạn muốn hủy lịch ${cancel.title} vào ${formatAppointment(cancel.starts_at)}?`}</p>
        <div className="cp-actions"><button className="cp-danger" type="button" onClick={cancelAppointment} disabled={working}>
          {working ? 'Đang xử lý…' : cancel.can_withdraw ? 'Xác nhận rút yêu cầu' : 'Xác nhận hủy lịch'}</button>
          <button className="cp-secondary" type="button" onClick={() => setCancel(null)} disabled={working}>{cancel.can_withdraw ? 'Giữ yêu cầu' : 'Giữ lịch'}</button></div>
      </div>}
    </Modal>
  </div>;
}

function Thread({ id, draft, onDraft, onSent, pendingMessages }) {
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
  useEffect(() => {
    if (list.current && nearBottom.current) list.current.scrollTop = list.current.scrollHeight;
  }, [messages]);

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
      setMessages((previous) => [...new Map([...previous, item].map((message) => [message.id, message])).values()].sort((a, b) => a.seq - b.seq));
    } catch (failure) {
      setError(failure.message || 'Chưa gửi được. Nội dung đã được giữ lại để thử lại.');
    } finally {
      if (pendingMessages.current.has(id)) pendingMessages.current.get(id).busy = false;
      setSending(false);
    }
  }

  return <div className="cp-thread">
    {loading && <p role="status">Đang tải tin nhắn…</p>}
    {error && <p role="alert">{error} <button type="button" onClick={() => void load()}>Tải lại hội thoại</button></p>}
    {before > 0 && <button type="button" disabled={pageBusy === before} onClick={() => void load(before)}>Tải tin nhắn cũ hơn</button>}
    <ol ref={list} className="customer-live-messages" aria-label="Tin nhắn" onScroll={(event) => { const node = event.currentTarget; nearBottom.current = node.scrollHeight - node.scrollTop - node.clientHeight < 90; }}>
      {!loading && !messages.length && <li className="cp-chat-empty">Hãy gửi lời chào để bắt đầu trao đổi.</li>}
      {messages.map((item, index) => <Fragment key={item.id}>
        {index > 0 && item.seq > messages[index - 1].seq + 1 && !checkedGaps.includes(item.seq) && (
          <li><button type="button" disabled={pageBusy === item.seq} onClick={() => void load(item.seq, messages[index - 1].seq)}>
            Tải thêm tin nhắn ở đoạn này
          </button></li>
        )}
        <li data-own={item.sender_role === 'customer'}>
          <small>{item.sender_role === 'customer' ? 'Bạn' : 'Tư vấn viên'} · {clock.format(new Date(item.sent_at))}</small>
          <p>{item.content}</p>
          {item.sender_role === 'customer' && <small>{messageReceipt(signals.receipt?.peer, item.seq)}</small>}
        </li>
      </Fragment>)}
    </ol>
    {signals.typing && <p role="status">Tư vấn viên đang soạn tin…</p>}
    <form onSubmit={send} className="cp-composer">
      <textarea aria-label="Tin nhắn" placeholder="Nhập tin nhắn…" value={draft} maxLength={4000} rows={2}
        onChange={(event) => { onDraft(event.target.value); signals.sendTyping(event.target.value); }} />
      <button className="cp-primary" type="submit" disabled={!draft.trim() || sending}><Send size={16} /> {sending ? 'Đang gửi…' : 'Gửi tin'}</button>
    </form>
  </div>;
}
