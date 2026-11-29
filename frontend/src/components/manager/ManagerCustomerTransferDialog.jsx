import { useRef, useState } from 'react';
import { managerApi } from '../../api/managerApi';
import { salesCopilotApi } from '../../api/salesCopilotApi';
import { useLoad } from '../../hooks/useLoad';
import { AdminDialog } from '../common/AdminDialog';

export function ManagerCustomerTransferDialog({ customer, onComplete, onClose }) {
  const [advisorId, setAdvisorId] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const inFlight = useRef(false);
  const options = useLoad(() => managerApi.getTransferOptions(customer.id), customer.id);
  const advisors = options.data || [];
  const canSubmit = !options.isRefreshing && advisors.some(advisor => advisor.id === advisorId) && reason.trim();

  async function transfer(event) {
    event.preventDefault();
    if (inFlight.current || !canSubmit) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      await salesCopilotApi.transferCustomer(customer.id, advisorId, customer.advisor_id, reason.trim());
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

  return <AdminDialog title={`Bàn giao khách hàng · ${customer.name}`} onClose={onClose} busy={busy}>
    <form className="md-today-actions" onSubmit={transfer}>
      {options.isRefreshing ? <p role="status">Đang tải tư vấn viên tiếp nhận…</p>
        : options.error ? <p role="alert">{options.error} <button type="button" onClick={options.reload}>Thử lại</button></p>
          : !advisors.length ? <p>Chưa có tư vấn viên khác có thể tiếp nhận khách hàng này.</p>
            : <>
              <label>Tư vấn viên tiếp nhận
                <select required value={advisorId} disabled={busy} onChange={event => setAdvisorId(event.target.value)}>
                  <option value="">Chọn tư vấn viên</option>
                  {advisors.map(advisor => <option key={advisor.id} value={advisor.id}>{advisor.name}</option>)}
                </select>
              </label>
              <label>Lý do bàn giao
                <input required maxLength={400} value={reason} disabled={busy} onChange={event => setReason(event.target.value)} />
              </label>
              <button className="md-btn md-btn--primary" type="submit" disabled={busy || !canSubmit}>
                {busy ? 'Đang bàn giao…' : 'Xác nhận bàn giao'}
              </button>
            </>}
      <button className="md-link-btn" type="button" disabled={busy} onClick={onClose}>Đóng</button>
      {error && <p className="md-state md-state--error" role="alert">{error}</p>}
    </form>
  </AdminDialog>;
}
