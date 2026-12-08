import { useEffect, useRef, useState } from 'react';
import { CalendarDays, Check, ChevronRight, MapPin, MessageCircle, Phone, RefreshCw, Search } from 'lucide-react';
import { salesCopilotApi } from '../../api/salesCopilotApi';
import { useLoad } from '../../hooks/useLoad';

import { clock, dateInput, formatAppointment } from './customerPortalDates';

const searchText = (value) => value.toLocaleLowerCase('vi').normalize('NFD').replace(/\p{Diacritic}/gu, '').replace(/đ/g, 'd');
const automaticLabel = 'Hệ thống đề xuất tư vấn viên';

function AdvisorChoices({ directory, choice, onChoose, disabled, reload, error }) {
  const advisors = directory?.advisors || [];
  const canChoose = advisors.some(advisor => advisor.selectable);
  const canReceiveNow = advisors.some(advisor => advisor.available_now);
  return <fieldset className="cp-booking-advisor"><legend>Tư vấn viên</legend>
    {directory?.current_advisor_name && <p className="cp-meta">Đang phụ trách · {directory.current_advisor_name}</p>}
    {error ? <p role="alert">{error} <button type="button" className="cp-link" onClick={reload}>Thử lại</button></p>
      : !directory ? <p role="status">Đang tải tư vấn viên…</p> : <>
        <label className="cp-advisor-option cp-advisor-auto">
          <input type="radio" name="advisor-choice" value="" checked={!choice} disabled={disabled} onChange={() => onChoose('')} />
          <span><strong>{automaticLabel}</strong><small>Ưu tiên người đang phụ trách và cân bằng tải trong showroom.</small></span>
        </label>
        {advisors.map((advisor) => <label className="cp-advisor-option" key={advisor.id}>
          <input type="radio" name="advisor-choice" value={advisor.id} checked={choice === advisor.id} disabled={disabled || !advisor.selectable}
            onChange={() => onChoose(advisor.id)} />
          <span className="cp-avatar" aria-hidden="true">{advisor.name.trim().charAt(0).toUpperCase()}</span>
          <span className="cp-advisor-copy"><strong>{advisor.name}{advisor.id === directory.current_advisor_id && ' · Đang phụ trách'}</strong>
            <small>{advisor.showroom}</small>
            <small>{advisor.active_customers} khách đang phụ trách</small>
            {advisor.reason && <small>{advisor.reason}</small>}
          </span>
          <span className="cp-presence" data-online={advisor.online}>{advisor.online ? 'Online' : 'Offline'}</span>
        </label>)}
        {!canChoose ? <p>Hiện chưa thể chọn tư vấn viên tại showroom này. Bạn có thể để hệ thống đề xuất và gửi yêu cầu chờ phân công.</p>
          : !canReceiveNow && <p>Bạn vẫn có thể chọn tư vấn viên. Nếu gửi yêu cầu bây giờ, yêu cầu có thể phải chờ đến ca tiếp nhận.</p>}
      </>}
  </fieldset>;
}

export function CustomerBooking({ currentUser, profile, initial, onDone, onChat, onAppointments, advisorConversationId, embedded = false, models }) {
  const { kind, model: initialModel, appointment } = initial;
  const rooms = useLoad(() => salesCopilotApi.getCustomerShowrooms(kind, appointment?.id));
  const [model, setModel] = useState(initialModel || '');
  const [selectedRoomId, setRoomId] = useState(initial.showroomId || '');
  const roomId = rooms.data?.some((room) => room.id === selectedRoomId) ? selectedRoomId : '';
  const [roomSearch, setRoomSearch] = useState('');
  const [advisorId, setAdvisorId] = useState('');
  const [day, setDay] = useState('');
  const [start, setStart] = useState('');
  const [hold, setHold] = useState(null);
  const [alternatives, setAlternatives] = useState([]);
  const [reserving, setReserving] = useState(false);
  const reserveInFlight = useRef(false);
  const mounted = useRef(false);
  const [name, setName] = useState(currentUser.display_name);
  const [enteredPhone, setPhone] = useState(null);
  const phone = enteredPhone ?? profile?.phone ?? '';
  const [notes, setNotes] = useState('');
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const pending = useRef(null);
  const bookingId = appointment?.id;
  const directory = useLoad(() => roomId && !bookingId
    ? salesCopilotApi.getShowroomAdvisors(roomId, kind).then(data => ({ ...data, roomId })) : Promise.resolve(null),
  `${roomId}:${kind}:${bookingId || ''}`);
  const roster = directory.data?.roomId === roomId ? directory.data : null;
  const reloadAdvisors = directory.reload;
  useEffect(() => {
    if (!roomId || bookingId) return;
    const timer = window.setInterval(reloadAdvisors, 30000);
    window.addEventListener('focus', reloadAdvisors);
    return () => { window.clearInterval(timer); window.removeEventListener('focus', reloadAdvisors); };
  }, [roomId, bookingId, reloadAdvisors]);
  const slots = useLoad(
    () => roomId && day ? salesCopilotApi.getCustomerSlots({ showroom_id: roomId, day,
      ...(bookingId ? { task_id: bookingId } : advisorId ? { advisor_id: advisorId } : {}) }) : Promise.resolve(null),
    `${roomId}:${day}:${bookingId || ''}:${advisorId}`,
  );
  const canCheck = Boolean(roomId && day);
  const available = canCheck && !slots.isRefreshing ? slots.data?.slots || [] : [];
  const confirmedSlot = hold ? start : null;
  const reloadSlots = slots.reload;
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  useEffect(() => {
    if (!hold) return;
    const timer = window.setTimeout(() => {
      setHold(null);
      setStart('');
      setError('Giữ chỗ đã hết hạn. Hãy chọn giờ trống để giữ lại.');
      reloadSlots();
    }, Math.max(0, Date.parse(hold.expires_at) - Date.now()));
    return () => {
      window.clearTimeout(timer);
      void salesCopilotApi.releaseAppointmentHold(hold.id).catch(() => {});
    };
  }, [hold, reloadSlots]);
  const room = rooms.data?.find((item) => item.id === roomId);
  const selectedRoomAccepting = roster ? roster.advisors.some(advisor => advisor.selectable) : room?.accepting;
  const matchingRooms = (rooms.data || []).filter((item) => item.id === roomId
    || searchText([item.name, item.address, item.city].filter(Boolean).join(' ')).includes(searchText(roomSearch.trim())));
  const selectedAdvisor = roster?.advisors.find(advisor => advisor.id === advisorId);
  const handover = roster?.current_advisor_id && ((roster.current_showroom_id && roster.current_showroom_id !== roomId)
    || (advisorId ? advisorId !== roster.current_advisor_id : !roster.advisors.some(advisor => advisor.id === roster.current_advisor_id)));
  const date = dateInput.format(new Date());
  const title = appointment ? 'Đổi lịch hẹn' : kind === 'test_drive' ? 'Đăng ký lái thử' : 'Đặt lịch tư vấn';

  function clearSlot() {
    setHold(null);
    setStart('');
    setAlternatives([]);
    setError('');
  }

  async function chooseSlot(value) {
    if (reserveInFlight.current || busy || confirmedSlot === value) return;
    reserveInFlight.current = true;
    setReserving(true);
    setError('');
    setAlternatives([]);
    try {
      const saved = await salesCopilotApi.reserveAppointmentSlot({
        showroom_id: roomId, starts_at: value,
        ...(bookingId ? { task_id: bookingId } : advisorId ? { advisor_id: advisorId } : {}),
      });
      if (!mounted.current) {
        void salesCopilotApi.releaseAppointmentHold(saved.id).catch(() => {});
        return;
      }
      setDay(dateInput.format(new Date(value)));
      setStart(value);
      setHold(saved);
    } catch (failure) {
      if (!mounted.current) return;
      clearSlot();
      setError(failure.message || 'Chưa giữ được khung giờ.');
      setAlternatives(failure.detail?.alternatives || []);
      reloadSlots();
    } finally {
      reserveInFlight.current = false;
      if (mounted.current) setReserving(false);
    }
  }

  async function submit(event) {
    event.preventDefault();
    if (reserveInFlight.current || pending.current?.busy || ((bookingId || start) && !confirmedSlot)) return;
    if (hold && Date.parse(hold.expires_at) <= Date.now()) {
      clearSlot();
      setError('Giữ chỗ đã hết hạn. Hãy chọn giờ trống để giữ lại.');
      reloadSlots();
      return;
    }
    const contact = phone.replace(/\s+/g, '');
    if (!bookingId && !/^0[0-9]{9,10}$/.test(contact)) {
      setError('Nhập số điện thoại Việt Nam hợp lệ.');
      return;
    }
    const values = { showroom_id: roomId || null, starts_at: confirmedSlot, ...(hold ? { hold_id: hold.id } : {}) };
    if (!bookingId) Object.assign(values, { kind, model: model || null, advisor_id: advisorId || null, name, phone: contact, notes, preferred_day: day || null });
    const signature = JSON.stringify(values);
    const requestId = pending.current?.signature === signature ? pending.current.id : crypto.randomUUID();
    pending.current = { id: requestId, signature, busy: true };
    setBusy(true);
    setError('');
    try {
      const response = bookingId
        ? { status: 'confirmed', appointment: await salesCopilotApi.rescheduleCustomerAppointment(bookingId, values) }
        : await salesCopilotApi.bookCustomerAppointment({ ...values, request_id: requestId });
      setResult(response);
      setHold(null);
      onDone();
    } catch (failure) {
      setError(failure.message || 'Chưa thể gửi yêu cầu.');
      if (failure.status === 409) {
        setHold(null);
        setStart('');
        setAlternatives(failure.detail?.alternatives || []);
        slots.reload();
        reloadAdvisors();
      }
    } finally {
      pending.current.busy = false;
      setBusy(false);
    }
  }

  if (result) return <section className="cp-panel cp-success">
    <span className="cp-success-icon"><Check size={26} /></span>
    <h1>{bookingId ? 'Đã đổi lịch hẹn' : result.status === 'confirmed' ? 'Lịch hẹn đã được xác nhận'
      : result.assignment_status === 'waiting' ? 'Yêu cầu đang chờ phân công' : 'Đã gửi yêu cầu'}</h1>
    <p>{result.appointment ? formatAppointment(result.appointment.starts_at) + ' · ' + result.appointment.location : result.message}</p>
    {result.advisor_name && <p>Tư vấn viên phụ trách · {result.advisor_name}</p>}
    <div className="cp-actions">
      {result.conversation_id && result.assignment_status !== 'waiting' && <button className="cp-primary" type="button" onClick={() => onChat(result.conversation_id)}><MessageCircle size={17} /> Nhắn tư vấn viên</button>}
      <button className="cp-secondary" type="button" onClick={onAppointments}>Xem lịch hẹn <ChevronRight size={16} /></button>
    </div>
  </section>;

  const availableModels = models || [];

  return <section className={`cp-booking${embedded ? ' cp-booking-embedded' : ''}`}>
    <div className="cp-page-title cp-title-actions">
      <div>{embedded ? <h3>{title}</h3> : <h1>{title}</h1>}
        {!!rooms.data?.length && <p>Chọn showroom và ngày để xem giờ trống theo giờ Việt Nam.</p>}</div>
      {!appointment && <button className="cp-secondary" type="button" onClick={onAppointments}><CalendarDays size={17} /> Xem lịch và yêu cầu đã gửi</button>}
    </div>
    {!rooms.data?.length ? <div className="cp-panel cp-empty">
      <span className="cp-square-icon"><MapPin size={22} aria-hidden="true" /></span>
      {rooms.isRefreshing ? <p role="status">Đang tải showroom…</p> : <>
        <h2>{rooms.error ? 'Chưa tải được danh sách showroom' : 'Chưa có showroom tiếp nhận'}</h2>
        <p role={rooms.error ? 'alert' : undefined}>{rooms.error || 'Các showroom đang hoạt động và có tư vấn viên sẽ hiển thị tại đây.'}</p>
        <div className="cp-actions">
          <button className="cp-secondary" type="button" onClick={rooms.reload}><RefreshCw size={16} aria-hidden="true" /> Tải lại danh sách</button>
          {advisorConversationId && <button className="cp-primary" type="button" onClick={() => onChat(advisorConversationId)}>
            <MessageCircle size={17} aria-hidden="true" /> Nhắn tư vấn viên
          </button>}
        </div>
      </>}
    </div> : <form className="cp-booking-grid" onSubmit={submit}>
      <div className="cp-panel cp-form">
        {bookingId ? <strong>{appointment.title}</strong> : <div className="cp-field"><label htmlFor="cp-booking-model">Dòng xe {kind === 'test_drive' ? '' : '(tùy chọn)'}</label>
          <select id="cp-booking-model" value={model} required={kind === 'test_drive'} onChange={(event) => setModel(event.target.value)} disabled={busy}>
            <option value="">Chọn dòng xe</option>
            {availableModels.map((value) => <option key={value}>{value}</option>)}
          </select>
        </div>}
        {(rooms.data?.length || 0) > 1 && <label className="cp-search cp-showroom-search"><Search size={18} aria-hidden="true" />
          <input aria-label="Tìm showroom" placeholder="Tìm theo tên, địa chỉ hoặc tỉnh thành" value={roomSearch} onChange={(event) => setRoomSearch(event.target.value)} />
        </label>}
        <div className="cp-field"><label htmlFor="cp-booking-showroom">Showroom</label>
          <select id="cp-booking-showroom" value={roomId} required onChange={(event) => { setRoomId(event.target.value); setAdvisorId(''); clearSlot(); }} disabled={busy || reserving}>
            <option value="">Chọn showroom</option>
            {matchingRooms.map((item) => <option value={item.id} key={item.id}>
              {item.name}{(item.id === roomId ? selectedRoomAccepting : item.accepting) === false ? ' · Có thể gửi yêu cầu chờ' : ''}</option>)}
          </select>
        </div>
        {!matchingRooms.length && <p>Chưa tìm thấy showroom phù hợp.</p>}
        {selectedRoomId && !roomId && <p role="status">Showroom đã chọn chưa tiếp nhận loại yêu cầu này. Bạn có thể chọn showroom khác.</p>}
        {room?.address && <p className="cp-meta"><MapPin size={16} /> {room.address}</p>}
        {room?.phone && <p className="cp-meta"><Phone size={16} /> {room.phone}</p>}
        {roomId && !bookingId && <AdvisorChoices directory={roster} choice={advisorId} disabled={busy || reserving}
          error={directory.error} reload={reloadAdvisors} onChoose={(id) => { setAdvisorId(id); clearSlot(); }} />}
        <label>Ngày mong muốn
          <input type="date" min={date} value={day} required={Boolean(bookingId)} disabled={busy || reserving} onChange={(event) => { setDay(event.target.value); clearSlot(); }} />
        </label>
        {canCheck && (slots.isRefreshing ? <p role="status">Đang kiểm tra giờ trống…</p> :
          slots.error ? <p role="alert">{slots.error} <button type="button" className="cp-link" onClick={slots.reload}>Thử lại</button></p> :
          available.length ? <fieldset className="cp-slot-list"><legend>Khung giờ khả dụng</legend>
            {available.map((value) => <button className="cp-secondary" type="button" aria-pressed={value === start}
              disabled={busy || reserving} key={value} onClick={() => void chooseSlot(value)}>{clock.format(new Date(value))}</button>)}
          </fieldset> : <p>Chưa có giờ đặt trực tiếp cho ngày này. {bookingId ? 'Hãy chọn ngày khác.' : 'Bạn có thể gửi yêu cầu để tư vấn viên liên hệ.'}</p>)}
        {reserving && <p role="status">Đang giữ khung giờ…</p>}
        {!!alternatives.length && <fieldset className="cp-slot-list"><legend>Giờ thay thế</legend>
          {alternatives.map(slot => <button className="cp-secondary" type="button" key={slot.starts_at}
            disabled={busy || reserving} onClick={() => void chooseSlot(slot.starts_at)}>{formatAppointment(slot.starts_at)}</button>)}
        </fieldset>}
      </div>
      <div className="cp-panel cp-form">
        <h2><CalendarDays size={20} /> {bookingId ? 'Xác nhận giờ mới' : 'Thông tin liên hệ'}</h2>
        {!bookingId && <>
          <label>Họ và tên<input autoComplete="name" required maxLength={120} value={name} disabled={busy} onChange={(event) => setName(event.target.value)} /></label>
          <label>Số điện thoại<input type="tel" autoComplete="tel" required maxLength={20} value={phone} disabled={busy} onChange={(event) => setPhone(event.target.value)} /></label>
          <label>Nhu cầu của bạn (tùy chọn)<textarea rows={3} maxLength={500} value={notes} disabled={busy} onChange={(event) => setNotes(event.target.value)} /></label>
        </>}
        {room && <div className="cp-summary cp-booking-review">
          <strong>Xác nhận lựa chọn</strong><span>Showroom · {room.name}</span>
          <span>Tư vấn viên · {bookingId ? 'Giữ người đang phụ trách' : selectedAdvisor?.name || automaticLabel}</span>
          {confirmedSlot && <span>{formatAppointment(confirmedSlot)} · Giữ đến {clock.format(new Date(hold.expires_at))}</span>}
          {handover && <span>Yêu cầu được chuyển cho quản lý xác nhận bàn giao. Tư vấn viên hiện tại vẫn phụ trách trong thời gian chờ.</span>}
          {selectedAdvisor && !selectedAdvisor.online && <span>Tư vấn viên đang offline. Phản hồi có thể chậm hơn.</span>}
        </div>}
        {error && <p className="cp-error" role="alert">{error}</p>}
        <button className="cp-primary" type="submit" disabled={busy || reserving || !roomId || (!bookingId && (!roster || Boolean(advisorId && !selectedAdvisor?.selectable)))
          || (canCheck && slots.isRefreshing) || Boolean(bookingId && !confirmedSlot)}>
          {busy ? 'Đang lưu…' : bookingId ? 'Xác nhận đổi lịch' : confirmedSlot ? 'Xác nhận đặt lịch' : 'Gửi yêu cầu'}
        </button>
      </div>
    </form>}
  </section>;
}
