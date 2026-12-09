import { useState } from 'react';
import { managerApi } from '../api/managerApi';
import { useLoad } from '../../../shared/hooks/useLoad';
import { useLiveEvent } from '../../../shared/realtime/useLiveEvent';
import { DataTable } from '../../../shared/components/common/DataTable';
import { AdminDialog } from '../../../shared/components/common/AdminDialog';

const weekdays = ['Thứ hai', 'Thứ ba', 'Thứ tư', 'Thứ năm', 'Thứ sáu', 'Thứ bảy', 'Chủ nhật'];
const formatTime = value => new Intl.DateTimeFormat('vi-VN', {
  dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
}).format(new Date(value));

function ScheduleEditor({ entry, showrooms, busy, onClose, onSave }) {
  const { type, row } = entry;
  const isShift = type === 'shifts';
  const [form, setForm] = useState(isShift ? {
    showroom_id: row?.showroom_id || '', weekday: row?.weekday ?? 0,
    starts_at: row?.starts_at || '', ends_at: row?.ends_at || '',
  } : { starts_at: '', ends_at: '', reason: '' });
  const change = key => event => setForm(prev => ({ ...prev, [key]: event.target.value }));
  return <form className="manager-account-form" onSubmit={event => {
    event.preventDefault();
    const values = isShift ? { ...form, weekday: Number(form.weekday) } : {
      ...form, starts_at: `${form.starts_at}:00+07:00`, ends_at: `${form.ends_at}:00+07:00`,
    };
    onSave(type, row?.id, values);
  }}>
    {isShift && <>
      <label>Showroom<select value={form.showroom_id} required onChange={change('showroom_id')}>
        <option value="">Chọn showroom</option>
        {showrooms.map(room => <option key={room.id} value={room.id}>{room.name}</option>)}
      </select></label>
      <label>Ngày trong tuần<select value={form.weekday} onChange={change('weekday')}>
        {weekdays.map((day, i) => <option key={day} value={i}>{day}</option>)}
      </select></label>
    </>}
    <label>Bắt đầu<input type={isShift ? 'time' : 'datetime-local'} value={form.starts_at}
      onChange={change('starts_at')} required /></label>
    <label>Kết thúc<input type={isShift ? 'time' : 'datetime-local'} value={form.ends_at}
      onChange={change('ends_at')} required /></label>
    {!isShift && <label>Lý do nghỉ, giải lao hoặc chặn lịch<input value={form.reason}
      onChange={change('reason')} maxLength={255} /></label>}
    <div className="admin-dialog-actions">
      <button type="button" className="md-btn md-btn--outline" onClick={onClose} disabled={busy}>Hủy</button>
      <button type="submit" className="md-btn md-btn--primary" disabled={busy}>{busy ? 'Đang lưu…' : 'Lưu'}</button>
    </div>
  </form>;
}

export function ManagerAdvisorSchedule({ advisor, showrooms, onClose }) {
  const id = advisor.advisor_id;
  const { data, status, error, reload } = useLoad(() => managerApi.getAvailability(id), `schedule-${id}`);
  const [entry, setEntry] = useState(null);
  const [message, setMessage] = useState('');
  const [failure, setFailure] = useState('');
  const [busy, setBusy] = useState(false);
  const assigned = showrooms.filter(room => room.status === 'active' && room.advisor_ids.includes(id));
  const roomName = roomId => showrooms.find(room => room.id === roomId)?.name || roomId;

  useLiveEvent(({ event_type, payload }) => {
    if (event_type === 'live.ready' || (event_type === 'manager.changed' && payload.state === 'schedule')) reload();
  });

  function selectEntry(value) {
    setEntry(value);
    setFailure('');
    setMessage('');
  }

  async function save(type, itemId, values) {
    setBusy(true);
    setFailure('');
    try {
      await managerApi.saveAvailability(id, type, itemId, values);
      setEntry(null);
      setMessage('Đã cập nhật lịch làm việc.');
      reload();
    } catch (error) {
      setFailure(error.message || 'Không thể cập nhật lịch.');
    } finally {
      setBusy(false);
    }
  }

  const shiftColumns = [
    { id: 'day', label: 'Ngày', value: row => weekdays[row.weekday] },
    { id: 'room', label: 'Showroom', value: row => roomName(row.showroom_id) },
    { id: 'hours', label: 'Khung giờ', value: row => `${row.starts_at} – ${row.ends_at}` },
    { id: 'active', label: 'Trạng thái', value: row => row.active ? 'Hoạt động' : 'Đã đóng' },
    { id: 'action', label: 'Thao tác', required: true, render: row => <>
      <button type="button" onClick={() => selectEntry({ type: 'shifts', row })}>{row.active ? 'Sửa ca' : 'Mở lại'}</button>
      {row.active && <button type="button" onClick={() => selectEntry({ type: 'shifts', row, remove: true })}>Đóng ca</button>}
    </> },
  ];
  const blockColumns = [
    { id: 'start', label: 'Bắt đầu', value: row => formatTime(row.starts_at) },
    { id: 'end', label: 'Kết thúc', value: row => formatTime(row.ends_at) },
    { id: 'reason', label: 'Lý do', value: row => row.reason || '—' },
    { id: 'action', label: 'Thao tác', required: true, render: row => Date.parse(row.starts_at) > Date.now() &&
      <button type="button" onClick={() => selectEntry({ type: 'blocks', row, remove: true })}>Hủy khoảng nghỉ</button> },
  ];

  return <section className="manager-accounts-card showroom-section" aria-label={`Lịch làm việc của ${advisor.display_name}`}>
    <div className="showroom-actions showroom-detail-header">
      <h2>Lịch làm việc · {advisor.display_name}</h2>
      <button type="button" className="md-btn md-btn--outline" onClick={onClose}>Đóng lịch</button>
    </div>
    <p>Múi giờ Việt Nam (UTC+7). Ca làm việc lặp theo tuần.</p>
    {message && <p role="status">{message}</p>}
    <div className="showroom-actions">
      <button type="button" className="md-btn md-btn--primary" disabled={!assigned.length}
        onClick={() => selectEntry({ type: 'shifts' })}>Thêm ca làm việc</button>
      <button type="button" className="md-btn md-btn--outline" onClick={() => selectEntry({ type: 'blocks' })}>Thêm khoảng nghỉ</button>
    </div>
    {!assigned.length && <p>Gán tư vấn viên vào showroom đang hoạt động để thêm ca.</p>}
    <DataTable id={`shifts-${id}`} title="Ca làm việc hằng tuần" rows={data?.shifts || []} columns={shiftColumns}
      rowKey={row => row.id} status={status} error={error} onRefresh={reload} empty="Chưa có ca làm việc." />
    <DataTable id={`blocks-${id}`} title="Khoảng nghỉ và chặn lịch" rows={data?.blocks || []} columns={blockColumns}
      rowKey={row => row.id} status={status} error={error} onRefresh={reload} empty="Chưa có khoảng nghỉ sắp tới." />
    {entry && <AdminDialog title={entry.remove ? 'Xác nhận thay đổi lịch' : entry.type === 'shifts' ? 'Ca làm việc hằng tuần' : 'Thêm khoảng nghỉ'}
      onClose={() => selectEntry(null)} busy={busy}>
      {failure && <p role="alert">{failure}</p>}
      {entry.remove ? <>
        <p>{entry.type === 'shifts' ? 'Đóng ca làm việc này cho các tuần sắp tới?' : 'Hủy khoảng nghỉ đã chọn?'}</p>
        <div className="admin-dialog-actions">
          <button type="button" className="md-btn md-btn--outline" onClick={() => selectEntry(null)} disabled={busy}>Quay lại</button>
          <button type="button" className="md-btn md-btn--primary" onClick={() => save(entry.type, entry.row.id)} disabled={busy}>
            {busy ? 'Đang lưu…' : 'Xác nhận'}
          </button>
        </div>
      </> : <ScheduleEditor entry={entry} showrooms={assigned} busy={busy} onClose={() => selectEntry(null)} onSave={save} />}
    </AdminDialog>}
  </section>;
}
