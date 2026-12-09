import { ManagerPageHeading } from './ManagerPageHeading';
import { useState } from 'react';
import { MapPin, Plus, RefreshCw } from 'lucide-react';
import { DataTable } from '../../../shared/components/common/DataTable';
import { useTableQuery } from '../../../shared/components/common/useTableQuery';
import { managerApi } from '../api/managerApi';
import { useLoad } from '../../../shared/hooks/useLoad';
import { useLiveEvent } from '../../../shared/realtime/useLiveEvent';
import { DetailDialog } from '../../../shared/components/WorkspacePrimitives';
import { ManagerCustomerTransferDialog } from './ManagerCustomerTransferDialog';

const newShowroom = { name: '', address: '', city: '', phone: '', status: 'active', advisor_ids: [] };
const reasons = {
  showroom_unavailable: 'Showroom chưa có người đủ điều kiện và còn tải',
  no_capacity: 'Chưa có tư vấn viên đủ điều kiện và còn tải',
  owner_unavailable: 'Người phụ trách chưa thể tiếp nhận tại showroom đã chọn',
  customer_handover: 'Khách yêu cầu đổi tư vấn viên',
  customer_selected: 'Khách chọn tư vấn viên',
  manager_selected: 'Quản lý chọn tư vấn viên',
  weighted_least_load: 'Tỷ lệ tải thấp nhất',
};
const assignmentLabels = { automatic: 'Tự động', manual: 'Phân công thủ công', handover: 'Bàn giao', reassignment: 'Phân công lại' };
const formatDate = (value) => value ? new Intl.DateTimeFormat('vi-VN', {
  dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
}).format(new Date(value)) : 'Chưa nhận';

function intakeLabel(advisor) {
  if (!advisor.qualified) return 'Chưa đạt chuẩn';
  if (!advisor.accepting) return 'Tạm dừng';
  if (advisor.available) return 'Sẵn sàng';
  return advisor.load_ratio >= 1 ? 'Đã đầy tải' : 'Chưa thể tiếp nhận';
}

function ShowroomForm({ showroom, advisors, onSave, onCancel, busy }) {
  const [form, setForm] = useState(showroom);
  const change = (key, value) => setForm(current => ({ ...current, [key]: value }));
  const toggle = (id) => change('advisor_ids', form.advisor_ids.includes(id)
    ? form.advisor_ids.filter(item => item !== id) : [...form.advisor_ids, id]);
  return <form className="manager-accounts-card showroom-editor" onSubmit={event => {
    event.preventDefault();
    const { name, address, city, phone, status, advisor_ids } = form;
    onSave(showroom.id, { name, address, city, phone, status, advisor_ids });
  }}>
    <h2>{showroom.id ? 'Chỉnh sửa showroom' : 'Thêm showroom'}</h2>
    <div className="showroom-editor-grid">
      <fieldset className="showroom-fields">
        <legend>Thông tin showroom</legend>
        <label>Tên showroom<input value={form.name} onChange={e => change('name', e.target.value)} maxLength={160} required /></label>
        <label>Địa chỉ<input value={form.address} onChange={e => change('address', e.target.value)} maxLength={255} required /></label>
        <label>Tỉnh/thành phố<input value={form.city || ''} onChange={e => change('city', e.target.value)} maxLength={100} /></label>
        <label>Điện thoại<input type="tel" value={form.phone || ''} onChange={e => change('phone', e.target.value)} maxLength={30} /></label>
        <div className="showroom-field"><label htmlFor="showroom-editor-status">Trạng thái</label>
          <select id="showroom-editor-status" value={form.status} onChange={e => change('status', e.target.value)}>
          <option value="active">Đang hoạt động</option><option value="inactive">Tạm dừng</option>
          </select>
        </div>
      </fieldset>
      <fieldset className="showroom-members">
        <legend>Tư vấn viên thuộc showroom</legend>
        {form.status === 'active' && <p>Để showroom xuất hiện trong Cổng khách hàng, gắn ít nhất một tư vấn viên đang hoạt động và đạt chuẩn.</p>}
        {advisors.map(advisor => <label key={advisor.id}>
          <input type="checkbox" checked={form.advisor_ids.includes(advisor.id)} onChange={() => toggle(advisor.id)} />
          {advisor.name}{advisor.qualified ? '' : ' · Chưa đạt chuẩn'}
        </label>)}
        {form.advisor_ids.filter(id => !advisors.some(advisor => advisor.id === id)).map(id => (
          <label key={id}><input type="checkbox" checked onChange={() => toggle(id)} /> Tài khoản ngừng hoạt động</label>
        ))}
        {!advisors.length && <p>Chưa có tư vấn viên đang hoạt động.</p>}
      </fieldset>
    </div>
    <div className="manager-form-actions">
      <button className="md-btn md-btn--outline" type="button" onClick={onCancel} disabled={busy}>Hủy</button>
      <button className="md-btn md-btn--primary" type="submit" disabled={busy}>Lưu showroom</button>
    </div>
  </form>;
}

function AdvisorIntakeForm({ advisor, onSave, busy, onCancel }) {
  const [capacity, setCapacity] = useState(String(advisor.capacity));
  const [accepting, setAccepting] = useState(advisor.accepting);
  return <form className="showroom-inline-form" onSubmit={event => {
    event.preventDefault();
    onSave(advisor.id, { capacity: capacity ? Number(capacity) : null, accepting });
  }}>
    <label>Giới hạn điểm tải<input type="number" min="1" max="10000" value={capacity}
      onChange={event => setCapacity(event.target.value)} placeholder="Dùng mặc định" /></label>
    <label><input type="checkbox" checked={accepting} onChange={event => setAccepting(event.target.checked)} /> Nhận khách mới</label>
    <button className="manager-btn-secondary" type="submit" disabled={busy}>Lưu</button>
    <button className="manager-btn-secondary" type="button" onClick={onCancel} disabled={busy}>Hủy</button>
  </form>;
}

function QueueItem({ item, names, busy, showrooms, onAssign, onHistory, onMove }) {
  const [selected, setSelected] = useState(null);
  const [destination, setDestination] = useState('');
  const options = showrooms.filter(room => room.status === 'active' && room.id !== item.showroom_id);
  const preferred = item.eligible_advisor_ids.includes(item.preferred_advisor_id) ? item.preferred_advisor_id : '';
  const advisorId = selected && selected.preferred === item.preferred_advisor_id ? selected.id : preferred;
  const canAssign = advisorId && item.eligible_advisor_ids.includes(advisorId);
  return <div className="showroom-queue-action">
    <div className="showroom-actions">
      {!!item.eligible_advisor_ids.length && <>
        <select aria-label={`Tư vấn viên nhận khách ${item.name}`} value={advisorId} onChange={e => setSelected({ preferred: item.preferred_advisor_id, id: e.target.value })}>
          <option value="">Chọn tư vấn viên</option>
          {item.eligible_advisor_ids.map(id => <option key={id} value={id}>{names[id] || id}</option>)}
        </select>
        <button type="button" className="manager-btn-secondary" disabled={busy || !canAssign}
          onClick={() => onAssign(item.customer_id, advisorId)}>Phân công</button>
      </>}
      {!item.advisor_id && <button type="button" className="manager-btn-secondary" disabled={busy}
        onClick={() => onAssign(item.customer_id, null)}>Thử phân tự động</button>}
      <button className="md-link-btn" type="button" onClick={() => onHistory(item)} disabled={busy}>Lịch sử phân công</button>
    </div>
    {!!options.length && <div className="showroom-actions">
      <select aria-label={`Showroom mới cho ${item.name}`} value={destination} onChange={event => setDestination(event.target.value)}>
        <option value="">Chọn showroom khác</option>
        {options.map(room => <option key={room.id} value={room.id}>{room.name}</option>)}
      </select>
      <button type="button" className="md-link-btn" disabled={busy || !options.some(room => room.id === destination)}
        onClick={() => onMove(item.customer_id, destination)}>Chuyển hàng chờ</button>
    </div>}
  </div>;
}

function ShowroomDetail({ detail, customerControls, selectedId, busy, onEdit, onDelete, onReview, onClose }) {
  const room = detail.data?.showroom;
  return <section className="md-panel showroom-section" aria-label="Chi tiết showroom">
    <div className="showroom-actions showroom-detail-header">
      <h2 className="md-panel-title">{room?.id === selectedId ? room.name : 'Chi tiết showroom'}</h2>
      <button className="md-link-btn" type="button" onClick={onClose}>Đóng chi tiết</button>
    </div>
    {detail.error && <p role="alert">{detail.error} <button type="button" className="md-link-btn" onClick={detail.reload}>Thử lại</button></p>}
    {!detail.error && room?.id !== selectedId && <p role="status">Đang tải chi tiết showroom…</p>}
    {room?.id === selectedId && <>
      <p>{[room.address, room.city].filter(Boolean).join(' · ')} · {room.status === 'active' ? 'Đang hoạt động' : 'Tạm dừng'}</p>
      <p>{detail.data.staff.length} tư vấn viên · {detail.data.customer_total} khách hàng</p>
      <div className="showroom-actions">
        <button type="button" className="md-btn md-btn--primary" disabled={busy} onClick={() => onEdit(room)}>Sửa thông tin và nhân sự</button>
        <button type="button" className="md-btn md-btn--outline" disabled={busy} onClick={() => onReview(room.id)}>Rà soát phân công</button>
        {room.status === 'inactive' && <button type="button" className="md-btn md-btn--danger" disabled={busy} onClick={() => onDelete(room)}>Xóa showroom</button>}
      </div>
      <DataTable id="showroom-staff" title="Nhân sự showroom" rows={detail.data.staff} rowKey={row => row.id}
        empty="Chưa gắn tư vấn viên." columns={[
          { id: 'name', label: 'Tư vấn viên', required: true, value: row => row.name || 'Tài khoản ngừng hoạt động' },
          { id: 'intake', label: 'Tiếp nhận', value: row => !row.active ? 'Ngừng hoạt động' : !row.qualified ? 'Chưa đủ điều kiện' : row.available ? 'Có thể tiếp nhận' : 'Chưa thể tiếp nhận lúc này' },
          { id: 'customers', label: 'Khách tại showroom', sortable: true, value: row => row.showroom_customers },
          { id: 'all-customers', label: 'Tổng khách đang phụ trách', value: row => row.active_customers, hidden: true },
          { id: 'workload', label: 'Tải / giới hạn', value: row => `${row.workload} / ${row.capacity}` },
        ]} />
      <DataTable key={room.id} id="showroom-customers" title="Khách tại showroom" rows={detail.data.customers} rowKey={row => row.id}
        remote={{ controls: customerControls, total: detail.data.customer_filtered_total,
          fetchPage: async page => (await managerApi.getShowroom(room.id, page)).customers }}
        status={detail.isRefreshing ? 'loading' : detail.status} searchLabel="Tìm khách hàng hoặc tư vấn viên…"
        empty="Showroom chưa có khách hàng." columns={[
          { id: 'name', label: 'Khách hàng', required: true, value: row => row.name },
          { id: 'advisor', label: 'Tư vấn viên phụ trách', value: customerAdvisor },
          { id: 'assignment', label: 'Phân công', value: row => row.waiting ? 'Đang chờ' : '—' },
        ]} />
    </>}
  </section>;
}

const customerAdvisor = row => row.advisor_name
  || (row.advisor_id === '__pending_assignment__' ? 'Chưa phân công' : 'Tài khoản ngừng hoạt động');

function CustomerEditorDialog({ customer, rooms, busy, error, onClose, onSave }) {
  const [roomId, setRoomId] = useState('');
  const [advisorId, setAdvisorId] = useState('');
  const roster = useLoad(() => roomId ? managerApi.getShowroom(roomId, { page: 1, pageSize: 1 }) : Promise.resolve(null), roomId);
  const advisors = !roster.isRefreshing && roster.data?.showroom.id === roomId
    ? roster.data.staff.filter(row => row.active && row.can_assign) : [];
  return <DetailDialog title={customer.id ? 'Chỉnh sửa khách hàng' : 'Thêm khách hàng'} onClose={onClose}>
    <form className="showroom-editor" onSubmit={event => {
      event.preventDefault();
      const values = new FormData(event.currentTarget);
      const phone = values.get('phone').trim() || null;
      const contact = { name: values.get('name').trim() };
      if (!customer.id || phone !== (customer.phone || null)) contact.phone = phone;
      onSave(customer.id ? contact : { ...contact, showroom_id: roomId, advisor_id: advisorId });
    }}>
      <div className="showroom-fields">
        <label>Họ và tên<input name="name" maxLength={120} defaultValue={customer.name || ''} required disabled={busy} /></label>
        <label>Điện thoại<input name="phone" type="tel" maxLength={30} defaultValue={customer.phone || ''} disabled={busy} /></label>
        {!customer.id && <>
          <div className="showroom-field"><label htmlFor="customer-editor-room">Showroom</label>
          <select id="customer-editor-room" value={roomId} onChange={event => { setRoomId(event.target.value); setAdvisorId(''); }} required disabled={busy}>
            <option value="">Chọn showroom</option>
            {rooms.filter(room => room.status === 'active').map(room => <option key={room.id} value={room.id}>{room.name}</option>)}
          </select></div>
          <div className="showroom-field"><label htmlFor="customer-editor-advisor">Tư vấn viên</label>
          <select id="customer-editor-advisor" value={advisorId} onChange={event => setAdvisorId(event.target.value)}
            required disabled={busy || !advisors.length}>
            <option value="">Chọn tư vấn viên</option>
            {advisors.map(advisor => <option key={advisor.id} value={advisor.id}>{advisor.name}</option>)}
          </select></div>
        </>}
      </div>
      {roomId && roster.isRefreshing && <p role="status">Đang tải tư vấn viên…</p>}
      {roster.error && <p role="alert">{roster.error} <button type="button" onClick={roster.reload}>Thử lại</button></p>}
      {roomId && !roster.isRefreshing && !roster.error && !advisors.length && <p>Showroom này chưa có tư vấn viên có thể nhận khách.</p>}
      {error && <p className="md-state md-state--error" role="alert">{error}</p>}
      <div className="showroom-actions">
        <button type="button" className="md-btn md-btn--outline" onClick={onClose} disabled={busy}>Hủy</button>
        <button type="submit" className="md-btn md-btn--primary"
          disabled={busy || (!customer.id && !advisors.some(advisor => advisor.id === advisorId))}>Lưu khách hàng</button>
      </div>
    </form>
  </DetailDialog>;
}

export function ManagerShowroomsView() {
  const load = useLoad(managerApi.getShowrooms, 'manager-showrooms', 'Không thể tải danh sách showroom.');
  const controls = useTableQuery({ defaultSort: { id: 'created', order: 'asc' } });
  const { query } = controls;
  const assignment = useLoad(() => managerApi.getAssignmentOverview(query), JSON.stringify(query), 'Không thể tải thông tin phân công.');
  const [editor, setEditor] = useState(null);
  const [detailId, setDetailId] = useState(null);
  const [customerEditor, setCustomerEditor] = useState(null);
  const [accountTarget, setAccountTarget] = useState(null);
  const [transferCustomer, setTransferCustomer] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const customerControls = useTableQuery({ pageSize: 25 });
  const directoryControls = useTableQuery({ pageSize: 25 });
  const directory = useLoad(() => managerApi.getCustomers(directoryControls.query), JSON.stringify(directoryControls.query),
    'Không thể tải danh sách khách hàng.');
  const detail = useLoad(() => detailId ? managerApi.getShowroom(detailId, customerControls.query) : Promise.resolve(null), JSON.stringify([detailId, customerControls.query]));
  const [advisorEditor, setAdvisorEditor] = useState(null);
  const [history, setHistory] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const showrooms = load.data || [];
  const advisors = assignment.data?.advisors || [];
  const names = Object.fromEntries(advisors.map(advisor => [advisor.id, advisor.name]));
  const reload = () => { load.reload(); assignment.reload(); directory.reload(); if (detailId) detail.reload(); };
  useLiveEvent(({ event_type, payload }) => {
    if (event_type === 'live.ready' || (event_type === 'manager.changed'
      && ['lead', 'agenda', 'practice', 'account'].includes(payload.state))) reload();
  });

  const perform = async (action, message, done) => {
    setBusy(true);
    setNotice(null);
    try {
      const result = await action();
      done?.(result);
      if (message) {
        setNotice({ text: message });
        reload();
      }
    } catch (error) {
      setNotice({ text: error.message || 'Không thể lưu thay đổi.', error: true });
    } finally {
      setBusy(false);
    }
  };
  const showHistory = (item) => perform(() => managerApi.getAssignmentHistory(item.customer_id), null,
    entries => setHistory({ name: item.name, entries }));

  return <section className="manager-accounts-page showroom-page" aria-labelledby="manager-showrooms-title">
    <ManagerPageHeading icon={MapPin} titleId="manager-showrooms-title" title="Showroom & khu vực"
      description="Quản lý điểm tiếp nhận, hàng chờ phân công và tải của tư vấn viên.">
      <button type="button" className="md-btn md-btn--outline" onClick={reload}><RefreshCw size={15} aria-hidden="true" /> Làm mới</button>
      <button type="button" className="md-btn md-btn--primary" onClick={() => setEditor(newShowroom)} disabled={busy}>
        <Plus size={16} aria-hidden="true" /> Thêm showroom
      </button>
    </ManagerPageHeading>
    {notice && !customerEditor && <p className={notice.error ? 'md-state md-state--error' : 'showroom-notice'} role={notice.error ? 'alert' : 'status'}>{notice.text}</p>}
    {load.status === 'error' && <p className="md-state md-state--error" role="alert">{load.error}</p>}
    {load.status === 'loading' && !showrooms.length && <p className="md-state">Đang tải showroom…</p>}
    {editor && <ShowroomForm key={editor.id || 'new'} showroom={editor} advisors={advisors} busy={busy}
      onCancel={() => setEditor(null)} onSave={(id, data) => perform(
        () => managerApi.saveShowroom(id, data), 'Đã lưu showroom.', () => setEditor(null),
      )} />}
    {!editor && load.status === 'ready' && <>
      {!showrooms.length && <div className="manager-accounts-card showroom-empty">
        <span className="manager-page-icon"><MapPin size={22} aria-hidden="true" /></span>
        <div><strong>Chưa có showroom</strong><p>Thêm showroom và chọn tư vấn viên để bắt đầu nhận yêu cầu từ khu vực này.</p></div>
      </div>}
      {!!showrooms.length && <section className="md-panel manager-directory" aria-labelledby="showroom-directory-title">
        <h2 id="showroom-directory-title" className="md-panel-title">Điểm tiếp nhận</h2>
        <DataTable id="showroom-directory" title="Danh sách showroom" rows={showrooms} rowKey={row => row.id}
          searchLabel="Tìm showroom, địa chỉ hoặc tỉnh thành…"
          filters={[{ id: 'status', label: 'Tất cả trạng thái', value: row => row.status,
            options: [{ value: 'active', label: 'Đang hoạt động' }, { value: 'inactive', label: 'Tạm dừng' }] }]}
          columns={[
            { id: 'name', label: 'Showroom', required: true, sortable: true, value: row => row.name },
            { id: 'address', label: 'Địa chỉ', value: row => [row.address, row.city].filter(Boolean).join(' · ') },
            { id: 'phone', label: 'Điện thoại', value: row => row.phone },
            { id: 'status', label: 'Trạng thái', value: row => row.status === 'active' ? 'Đang hoạt động' : 'Tạm dừng',
              render: row => <span className="ui-status-badge" data-tone={row.status === 'active' ? 'success' : 'neutral'}>
                {row.status === 'active' ? 'Đang hoạt động' : 'Tạm dừng'}
              </span> },
            { id: 'members', label: 'Tư vấn viên', value: row => row.advisor_ids.length,
              render: row => <span title={row.advisor_ids.map(id => names[id] || 'Tài khoản ngừng hoạt động').join(', ')}>{row.advisor_ids.length}</span> },
            { id: 'action', label: 'Thao tác', required: true, render: row => <div className="showroom-actions">
              <button type="button" onClick={() => { setDetailId(row.id); customerControls.reset(); }} disabled={busy}>Chi tiết</button>
              <button type="button" onClick={() => setEditor(row)} disabled={busy || !assignment.data}>Chỉnh sửa</button>
            </div> },
          ]} />
      </section>}
    </>}
    {detailId && !editor && <ShowroomDetail detail={detail} customerControls={customerControls} selectedId={detailId} busy={busy}
      onEdit={setEditor} onDelete={setDeleteTarget} onClose={() => setDetailId(null)}
      onReview={id => perform(() => managerApi.reviewShowroomAssignment(id), null, result => {
        setNotice({ text: result.queued ? `Đã đưa ${result.queued} khách vào hàng chờ phân công.` : 'Chưa có khách mới cần phân công lại.' });
        reload();
      })} />}
    <section className="md-panel showroom-section manager-directory" aria-labelledby="manager-customer-directory">
      <div className="showroom-actions showroom-detail-header">
        <h2 id="manager-customer-directory" className="md-panel-title">Danh sách khách hàng</h2>
        <button type="button" className="md-btn md-btn--outline" onClick={() => { setNotice(null); setCustomerEditor({}); }}
          disabled={busy || !showrooms.some(room => room.status === 'active')}>
          <Plus size={16} aria-hidden="true" /> Thêm khách hàng
        </button>
      </div>
      <DataTable id="manager-customers" title="Danh sách khách hàng" rows={directory.data?.items} rowKey={row => row.id}
        remote={{ controls: directoryControls, total: directory.data?.total_items || 0,
          fetchPage: async page => (await managerApi.getCustomers(page)).items }}
        bulkDisabled={busy} onBulkComplete={reload}
        bulkActions={[
          { id: 'disable', label: 'Vô hiệu hóa tài khoản', danger: true, eligible: row => row.account_active === true,
            description: 'Khách hàng sẽ bị đăng xuất. Hồ sơ và lịch sử nghiệp vụ được giữ lại.',
            run: row => managerApi.setCustomerAccountActive(row.id, false) },
          { id: 'restore', label: 'Khôi phục tài khoản', eligible: row => row.account_active === false,
            description: 'Khách hàng được khôi phục sẽ có thể đăng nhập lại.',
            run: row => managerApi.setCustomerAccountActive(row.id, true) },
        ]}
        status={directory.isRefreshing ? 'loading' : directory.status} onRefresh={directory.reload} error={directory.error}
        empty="Chưa tìm thấy khách hàng." searchLabel="Tìm tên, điện thoại, showroom hoặc tư vấn viên…"
        filters={[
          { id: 'profile_source', label: 'Hồ sơ nghiệp vụ', options: [{ value: 'demo', label: 'Hồ sơ mẫu Dashboard' }] },
          { id: 'showroom_id', label: 'Tất cả showroom', options: showrooms.map(room => ({ value: room.id, label: room.name })) },
          { id: 'advisor_id', label: 'Tất cả tư vấn viên', options: advisors.map(advisor => ({ value: advisor.id, label: advisor.name })) },
        ]}
        columns={[
          { id: 'name', label: 'Khách hàng', required: true, value: row => row.name },
          { id: 'phone', label: 'Điện thoại', value: row => row.phone || '—' },
          { id: 'showroom', label: 'Showroom', value: row => row.showroom_name || 'Chưa gắn showroom' },
          { id: 'advisor', label: 'Tư vấn viên phụ trách', value: customerAdvisor },
          { id: 'assignment', label: 'Phân công', value: row => row.waiting ? 'Đang chờ' : '—' },
          { id: 'account', label: 'Tài khoản cổng khách hàng', value: row => row.account_active == null
            ? (row.account_linked ? 'Không tìm thấy tài khoản' : 'Chưa có tài khoản')
            : row.account_active ? 'Hoạt động' : 'Đã vô hiệu hóa' },
          { id: 'action', label: 'Thao tác', required: true, render: row => <div className="showroom-actions">
            <button type="button" disabled={busy} onClick={() => { setNotice(null); setCustomerEditor(row); }}>Sửa</button>
            {row.advisor_name && !row.waiting && <button type="button" disabled={busy}
              onClick={() => setTransferCustomer(row)}>Bàn giao</button>}
            <button type="button" disabled={busy}
              onClick={() => showHistory({ customer_id: row.id, name: row.name })}>Lịch sử phân công</button>
            {typeof row.account_active === 'boolean' && <button type="button" disabled={busy} onClick={() => {
              setNotice(null);
              setAccountTarget(row);
            }}>{row.account_active ? 'Vô hiệu hóa tài khoản' : 'Khôi phục tài khoản'}</button>}
          </div> },
        ]} />
    </section>
    {accountTarget && <DetailDialog title={accountTarget.account_active ? 'Vô hiệu hóa tài khoản khách hàng' : 'Khôi phục tài khoản khách hàng'}
      onClose={() => { if (!busy) { setAccountTarget(null); setNotice(null); } }}>
      <p>{accountTarget.name}</p>
      {accountTarget.account_active && <p>Khách hàng sẽ bị đăng xuất. Hồ sơ và lịch sử nghiệp vụ được giữ lại.</p>}
      {notice?.error && <p role="alert">{notice.text}</p>}
      <div className="showroom-actions">
        <button className="md-btn md-btn--outline" type="button" disabled={busy}
          onClick={() => { setAccountTarget(null); setNotice(null); }}>Hủy</button>
        <button className="md-btn md-btn--primary" type="button" disabled={busy} onClick={() => {
          const active = !accountTarget.account_active;
          void perform(() => managerApi.setCustomerAccountActive(accountTarget.id, active),
            active ? 'Đã khôi phục tài khoản khách hàng.' : 'Đã vô hiệu hóa tài khoản khách hàng.',
            () => setAccountTarget(null));
        }}>Xác nhận</button>
      </div>
    </DetailDialog>}
    {customerEditor && <CustomerEditorDialog customer={customerEditor} rooms={showrooms} busy={busy} error={notice?.error ? notice.text : ''}
      onClose={() => { if (!busy) { setNotice(null); setCustomerEditor(null); } }}
      onSave={data => {
        const id = customerEditor.id;
        return perform(() => id ? managerApi.updateCustomer(id, data) : managerApi.createCustomer(data),
          id ? 'Đã cập nhật khách hàng.' : 'Đã thêm khách hàng.', () => {
            if (!id) directoryControls.reset();
            setCustomerEditor(null);
          });
      }} />}
    {transferCustomer && <ManagerCustomerTransferDialog customer={transferCustomer}
      onClose={() => setTransferCustomer(null)} onComplete={() => {
        setNotice({ text: 'Đã bàn giao khách hàng.' });
        reload();
      }} />}
    {deleteTarget && <DetailDialog title="Xóa showroom" onClose={() => { if (!busy) setDeleteTarget(null); }}>
      <p>Xóa showroom {deleteTarget.name}?</p>
      <div className="showroom-actions">
        <button className="md-btn md-btn--outline" type="button" disabled={busy} onClick={() => setDeleteTarget(null)}>Hủy</button>
        <button className="md-btn md-btn--danger" type="button" disabled={busy} onClick={() => {
          const target = deleteTarget;
          setDeleteTarget(null);
          void perform(() => managerApi.deleteShowroom(target.id), 'Đã xóa showroom.', () => setDetailId(null));
        }}>Xác nhận xóa</button>
      </div>
    </DetailDialog>}
    {assignment.status === 'error' && <p className="md-state md-state--error" role="alert">{assignment.error}</p>}
    {assignment.status === 'loading' && !assignment.data && <p className="md-state">Đang tải phân công…</p>}
    {(assignment.data || assignment.status === 'error') && <>
      <section className="md-panel showroom-section manager-directory">
        <h2 className="md-panel-title">Khách chờ phân công <span className="manager-count">{assignment.data?.queue_total ?? 0}</span></h2>
        <DataTable id="assignment-queue" title="Khách chờ phân công" rows={assignment.data?.queue} rowKey={row => row.customer_id}
          status={assignment.isRefreshing ? 'loading' : assignment.status} error={assignment.error}
          remote={{ controls, total: assignment.data?.queue_total || 0,
            fetchPage: async page => (await managerApi.getAssignmentOverview(page)).queue }} empty="Hàng chờ đang trống."
          bulkDisabled={busy} onBulkComplete={reload}
          bulkActions={[{ id: 'assign', label: 'Thử phân công tự động', eligible: row => !row.advisor_id,
            description: 'Hệ thống sẽ lần lượt tìm tư vấn viên đủ điều kiện và còn khả năng tiếp nhận cho từng khách.',
            run: row => managerApi.assignWaitingCustomer(row.customer_id) }]}
          searchLabel="Tìm khách hàng, số điện thoại hoặc showroom…"
          filters={[{ id: 'showroom_id', label: 'Tất cả showroom',
            options: showrooms.map(showroom => ({ value: showroom.id, label: showroom.name })) }]}
          columns={[
            { id: 'name', label: 'Khách hàng', required: true, value: row => row.name,
              render: row => <>{row.name}{row.phone && <small style={{ display: 'block', color: 'var(--color-text-secondary)' }}>{row.phone}</small>}</> },
            { id: 'showroom', label: 'Showroom', value: row => row.showroom_name || 'Chưa chọn showroom' },
            { id: 'created', label: 'Vào hàng chờ', sortable: true, value: row => formatDate(row.created_at) },
            { id: 'reason', label: 'Lý do', value: row => reasons[row.reason] || row.reason },
            { id: 'preferred', label: 'Khách muốn gặp', value: row => row.preferred_advisor_id ? names[row.preferred_advisor_id] || 'Tài khoản ngừng hoạt động' : 'Hệ thống đề xuất' },
            { id: 'owner', label: 'Người phụ trách', hidden: true,
              value: row => row.advisor_id ? names[row.advisor_id] || 'Tài khoản ngừng hoạt động' : 'Chưa phân công' },
            { id: 'actions', label: 'Thao tác', required: true, render: item => <QueueItem item={item} names={names} busy={busy} showrooms={showrooms}
              onMove={(id, room) => perform(() => managerApi.moveWaitingCustomer(id, room), 'Đã chuyển yêu cầu sang showroom mới.')}
              onHistory={showHistory} onAssign={(customerId, advisorId) => perform(
                () => managerApi.assignWaitingCustomer(customerId, advisorId), 'Đã phân công khách hàng.',
              )} /> },
          ]} />
      </section>
      <section className="md-panel showroom-section manager-directory">
        <h2 className="md-panel-title">Tải tiếp nhận của tư vấn viên</h2>
        <DataTable id="intake" title="Tải tiếp nhận của tư vấn viên" rowKey={row => row.id} rows={advisors}
          searchLabel="Tìm tư vấn viên hoặc showroom…" empty="Chưa có tư vấn viên đang hoạt động."
          columns={[
            { id: 'name', label: 'Tư vấn viên', required: true, sortable: true, value: advisor => advisor.name },
            { id: 'showrooms', label: 'Showroom', value: advisor => advisor.showrooms.join(', ') || 'Chưa gắn' },
            { id: 'intake', label: 'Tiếp nhận', value: intakeLabel, render: advisor =>
              <span className="ui-status-badge" data-tone={advisor.available ? 'success'
                : !advisor.accepting ? 'neutral' : 'warning'}>{intakeLabel(advisor)}</span> },
            { id: 'load', label: 'Tải / giới hạn', sortable: true, value: advisor => advisor.load_ratio,
              render: advisor => <><strong>{advisor.workload} / {advisor.capacity}</strong> · {Math.round(advisor.load_ratio * 100)}%</> },
            { id: 'attention', label: 'Khách cần xử lý', sortable: true, value: advisor => advisor.needs_attention },
            { id: 'last', label: 'Lần nhận gần nhất', sortable: true, value: advisor => formatDate(advisor.last_assigned_at),
              sortValue: advisor => advisor.last_assigned_at ? Date.parse(advisor.last_assigned_at) : null },
            { id: 'actions', label: 'Cấu hình', required: true,
              render: advisor => <button type="button" onClick={() => setAdvisorEditor(advisor.id)} disabled={busy}>Chỉnh sửa</button> },
          ]} />
        {advisorEditor && advisors.some(advisor => advisor.id === advisorEditor) && <AdvisorIntakeForm
          key={advisorEditor} advisor={advisors.find(advisor => advisor.id === advisorEditor)} busy={busy}
          onCancel={() => setAdvisorEditor(null)} onSave={(id, data) => perform(
            () => managerApi.saveAdvisorIntake(id, data), 'Đã lưu cấu hình tiếp nhận.', () => setAdvisorEditor(null),
          )} />}
      </section>
    </>}
    {history && <DetailDialog title={`Lịch sử phân công · ${history.name}`} className="assignment-history-dialog"
      onClose={() => setHistory(null)}>
      {history.entries.length ? <ol className="assignment-history-list" role="list">
        {history.entries.map(entry => {
          const label = assignmentLabels[entry.assignment_type];
          return <li key={entry.id}>
            <div className="assignment-history-meta">
              <span className="ui-status-badge" data-tone={label ? 'neutral' : 'warning'}>{label || 'Vào hàng chờ'}</span>
              <time dateTime={entry.occurred_at}>{formatDate(entry.occurred_at)}</time>
            </div>
            {entry.to_advisor_id && <p className="assignment-history-owner">
              Tiếp nhận · {names[entry.to_advisor_id] || entry.to_advisor_id}
            </p>}
            {entry.reason && <p>{reasons[entry.reason] || entry.reason}</p>}
          </li>;
        })}
      </ol> : <p className="assignment-history-empty">Chưa có lịch sử phân công.</p>}
    </DetailDialog>}
  </section>;
}
