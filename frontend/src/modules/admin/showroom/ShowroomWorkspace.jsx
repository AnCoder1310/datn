import { useState } from 'react';
import { managerApi } from '../api/managerApi';
import { DataTable } from '../../../shared/components/common/DataTable';
import { useTableQuery } from '../../../shared/components/common/useTableQuery';
import { DetailDialog } from '../../../shared/components/WorkspacePrimitives';
import { useLoad } from '../../../shared/hooks/useLoad';
import '../components/managerDashboard.css';

function ShowroomCustomers({ showroom }) {
  const controls = useTableQuery({ pageSize: 25 });
  const customers = useLoad(() => managerApi.scopedCustomers(showroom.id, controls.query),
    JSON.stringify(controls.query));
  const [customer, setCustomer] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  async function save(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const contact = {
        name: form.get('name').trim(),
        phone: form.get('phone').trim() || null,
      };
      if (customer.id) {
        await managerApi.saveScopedCustomer(customer.id, contact);
      } else {
        await managerApi.createScopedCustomer({ ...contact, showroom_id: showroom.id, advisor_id: form.get('advisor_id') });
      }
      setCustomer(null);
      setNotice(customer.id ? 'Đã cập nhật khách hàng.' : 'Đã thêm khách hàng.');
      customers.reload();
    } catch (failure) {
      setError(failure.message);
      if (failure.status === 404) customers.reload();
    } finally {
      setBusy(false);
    }
  }

  return <section className="manager-accounts-card">
    <h2>{showroom.name}</h2>
    <p>{showroom.address}</p>
    <button type="button" className="md-btn md-btn--primary" disabled={!customers.data?.assignable_advisors.length}
      onClick={() => { setError(''); setCustomer({}); }}>Thêm khách hàng</button>
    {notice && <p role="status">{notice}</p>}
    <DataTable id="scoped-customers" title="Khách hàng của showroom"
      rows={customers.data?.items} remote={{ controls, total: customers.data?.total_items || 0,
        fetchPage: async page => (await managerApi.scopedCustomers(showroom.id, page)).items }}
      status={customers.isRefreshing ? 'loading' : customers.status} error={customers.error}
      onRefresh={customers.reload} rowKey={row => row.id}
      columns={[
        { id: 'name', label: 'Khách hàng', required: true, value: row => row.name },
        { id: 'phone', label: 'Điện thoại', value: row => row.phone || '—' },
        { id: 'advisor', label: 'Tư vấn viên', value: row => row.advisor_name || 'Chưa phân công' },
        { id: 'action', label: 'Thao tác', required: true, render: row => <button type="button"
          onClick={() => { setError(''); setCustomer(row); }}>Sửa liên hệ</button> },
      ]} />
    {customer && <DetailDialog title={customer.id ? 'Sửa liên hệ khách hàng' : 'Thêm khách hàng'}
      onClose={() => { if (!busy) setCustomer(null); }}>
      <form className="showroom-editor" onSubmit={save}>
        <div className="showroom-fields">
          <label>Họ tên<input name="name" defaultValue={customer.name} maxLength={120} required /></label>
          <label>Điện thoại<input name="phone" type="tel" defaultValue={customer.phone || ''} maxLength={30} /></label>
          {!customer.id && <label>Tư vấn viên<select name="advisor_id" required defaultValue="">
            <option value="">Chọn tư vấn viên</option>
            {(customers.data?.assignable_advisors || []).map(advisor =>
              <option key={advisor.id} value={advisor.id}>{advisor.name}</option>)}
          </select></label>}
        </div>
        {error && <p role="alert">{error}</p>}
        <div className="showroom-actions">
          <button className="md-btn md-btn--outline" type="button" disabled={busy} onClick={() => setCustomer(null)}>Hủy</button>
          <button className="md-btn md-btn--primary" type="submit" disabled={busy}>Lưu</button>
        </div>
      </form>
    </DetailDialog>}
  </section>;
}

export default function ShowroomWorkspace({ currentUser, onLogout, notificationButton }) {
  const showrooms = useLoad(managerApi.scopedShowrooms, 'assigned-showrooms');
  const [selected, setSelected] = useState('');
  const rooms = showrooms.data || [];
  const current = rooms.find(room => room.id === selected) || rooms[0];

  return <main className="manager-accounts-page showroom-page">
    <header className="showroom-actions">
      <h1>Quản lý showroom</h1>
      <span>{currentUser.display_name}</span>
      {notificationButton}
      <button className="md-btn md-btn--outline" type="button" onClick={onLogout}>Đăng xuất</button>
    </header>
    {showrooms.status === 'loading' && <p role="status">Đang tải showroom…</p>}
    {showrooms.error && <p role="alert">{showrooms.error}</p>}
    {showrooms.status === 'ready' && !current && <p>Bạn chưa được cấp quyền vào showroom đang hoạt động.</p>}
    {rooms.length > 1 && <label>Showroom <select value={current.id} onChange={event => setSelected(event.target.value)}>
      {rooms.map(room => <option key={room.id} value={room.id}>{room.name}</option>)}
    </select></label>}
    <button className="md-btn md-btn--outline" type="button" disabled={showrooms.isRefreshing}
      onClick={showrooms.reload}>Tải lại showroom</button>
    {current && <ShowroomCustomers key={current.id} showroom={current} />}
  </main>;
}
