import { useRef, useState } from 'react';
import { UserRound } from 'lucide-react';
import { managerApi } from '../api/managerApi';
import { adminSalesApi } from '../api/adminSalesApi';
import { useLoad } from '../../../shared/hooks/useLoad';
import { AdminDialog } from '../../../shared/components/common/AdminDialog';

export function ManagerCustomerTransferDialog({ customer, onComplete, onClose }) {
  const [advisorId, setAdvisorId] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const inFlight = useRef(false);
  const options = useLoad(() => managerApi.getTransferOptions(customer.id), customer.id);
  const advisors = options.data || [];
  const hasOptions = !options.isRefreshing && !options.error && advisors.length > 0;
  const canSubmit = hasOptions && advisors.some(advisor => advisor.id === advisorId) && reason.trim();

  async function transfer(event) {
    event.preventDefault();
    if (inFlight.current || !canSubmit) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      await adminSalesApi.transferCustomer(customer.id, advisorId, customer.advisor_id, reason.trim());
      onComplete();
      onClose();
    } catch (failure) {
      setError(failure.message || 'Không thể bàn giao khách hàng.');
      options.reload();
    } finally {
      setBusy(false);
      inFlight.current = false;
    }
  }

  return <AdminDialog title="Bàn giao khách hàng" className="admin-compact-dialog"
    onClose={onClose} busy={busy}>
    <div className="admin-dialog-identity">
      <span className="admin-dialog-avatar" aria-hidden="true"><UserRound size={20} /></span>
      <div><strong>{customer.name}</strong></div>
    </div>
    <form onSubmit={transfer}>
      {hasOptions ? <div className="customer-transfer-fields">
        <label>Tư vấn viên tiếp nhận
          <select required value={advisorId} disabled={busy} onChange={event => setAdvisorId(event.target.value)}>
            <option value="">Chọn tư vấn viên</option>
            {advisors.map(advisor => <option key={advisor.id} value={advisor.id}>{advisor.name}</option>)}
          </select>
        </label>
        <label>Lý do bàn giao
          <textarea required rows={3} maxLength={400} value={reason} disabled={busy}
            onChange={event => setReason(event.target.value)} />
        </label>
      </div> : options.isRefreshing ? <p className="admin-dialog-description" role="status">Đang tải tư vấn viên tiếp nhận…</p>
        : options.error ? <p className="admin-dialog-description" role="alert">{options.error}</p>
          : <p className="admin-dialog-description" role="status">Chưa có tư vấn viên khác đủ điều kiện tiếp nhận khách hàng này.</p>}
      {error && <p className="admin-table-error" role="alert">{error}</p>}
      <div className="admin-dialog-actions">
        <button className="md-btn md-btn--outline" type="button" disabled={busy} onClick={onClose}>{hasOptions ? 'Hủy' : 'Đóng'}</button>
        {options.error && <button className="md-btn md-btn--primary" type="button" onClick={options.reload}>Thử lại</button>}
        {hasOptions && <button className="md-btn md-btn--primary" type="submit" disabled={busy || !canSubmit}>
          {busy ? 'Đang bàn giao…' : 'Xác nhận bàn giao'}
        </button>}
      </div>
    </form>
  </AdminDialog>;
}
