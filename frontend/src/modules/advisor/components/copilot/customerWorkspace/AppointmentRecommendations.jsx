import { useRef, useState } from 'react';
import { salesCopilotApi } from '../../../api/salesCopilotApi';
import { useAgendaResource } from '../../../../../shared/hooks/agendaResource';
import { TaskEditor } from './CreateTaskDialog';
import { DetailDialog } from '../../../../../shared/components/WorkspacePrimitives';
import { displayDateTime } from './workspaceData';

const labels = { test_drive: 'Lái thử', meeting: 'Gặp và tư vấn', callback: 'Gọi tư vấn' };
const operations = { create: 'Tạo lịch hẹn', update: 'Xem và đổi lịch', cancel: 'Xem và hủy lịch' };

export function AppointmentRecommendations({ customer, onSourceClick }) {
  const [selected, setSelected] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState('');
  const inFlight = useRef(false);
  const suggestions = useAgendaResource(customer.customerId, `appointment:${customer.analysisVersion ?? ''}`,
    () => salesCopilotApi.getIntelligence(customer.customerId), Boolean(customer.loaded));
  const pending = (suggestions.data?.proposals || []).filter((item) => item.status === 'pending' && item.customer_request);

  async function commit(proposal, approve, changes = {}) {
    if (inFlight.current) throw new Error('Đang lưu thay đổi.');
    inFlight.current = true;
    setBusy(true);
    setError('');
    setSaved('');
    try {
      await salesCopilotApi.reviewProposal(customer.customerId, proposal.id, approve, changes);
      setSelected(null);
      setSaved(!approve ? 'Đã bỏ qua đề xuất.' : proposal.operation === 'cancel' ? 'Đã hủy lịch.' : 'Đã lưu vào lịch.');
    } catch (failure) {
      setError(failure.message || 'Chưa lưu được. Vui lòng thử lại.');
      throw failure;
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  if (!suggestions.error && !pending.length && !selected && !saved) return null;
  return <section className="sw-rail-section sw-ci-proposals" aria-label="Đề xuất lịch hẹn">
    <h3>Đề xuất lịch hẹn</h3>
    {suggestions.error && <p role="alert">{suggestions.error} <button type="button" onClick={suggestions.reload}>Thử lại</button></p>}
    {saved && <p role="status">{saved}</p>}
    {error && !selected && <p role="alert">{error}</p>}
    {pending.map((item) => <article key={item.id} className="sw-ci-proposal-card">
      <strong>{labels[item.activity_kind]} · {customer.name}</strong>
      <p>{item.action}{item.vehicle && <> · {item.vehicle}</>}</p>
      {item.operation !== 'cancel' && <p>{item.starts_at ? displayDateTime(item.starts_at) : 'Chưa rõ giờ'}
        {item.activity_kind !== 'callback' && <> · {item.location || 'Chưa rõ địa điểm'}</>}</p>}
      <blockquote>{item.customer_request.quote}</blockquote>
      <div className="sw-inline-actions">
        {item.customer_request.conversation_id === customer.id && <button type="button" className="sw-text-button"
          onClick={() => onSourceClick(item.customer_request.message_id)}>Xem tin nguồn</button>}
        {item.customer_request.conversation_id !== customer.id && <button type="button" className="sw-text-button"
          onClick={async () => {
            setError('');
            try {
              const message = await salesCopilotApi.getAnalyzedSource(customer.customerId, item.analysis_id, item.customer_request.message_id);
              if (!message.content.includes(item.customer_request.quote)) throw new Error('Tin nguồn đã thay đổi.');
              setSelected({ ...item, sourceOnly: true, sourceMessage: message });
            } catch (failure) { setError(failure.message); }
          }}>Mở tin nguồn</button>}
        <button type="button" className="sw-text-button" disabled={busy} onClick={() => void commit(item, false).catch(() => {})}>Bỏ qua</button>
        <button type="button" className="sw-secondary-button" disabled={busy} onClick={() => { setError(''); setSaved(''); setSelected(item); }}>{operations[item.operation]}</button>
      </div>
    </article>)}
    {selected && <DetailDialog title={selected.sourceOnly ? 'Tin nhắn của khách' : operations[selected.operation]} onClose={() => { if (!busy) setSelected(null); }}>
      <p><strong>{customer.name} · {labels[selected.activity_kind]}</strong>{selected.vehicle && <> · {selected.vehicle}</>}</p>
      <blockquote>{selected.sourceMessage?.content || selected.customer_request.quote}</blockquote>
      {selected.sourceOnly ? <p>{displayDateTime(selected.sourceMessage.sent_at)}</p>
        : selected.operation === 'cancel' ? <>
          {error && <p role="alert">{error}</p>}
          <button type="button" className="sw-secondary-button" disabled={busy} onClick={() => void commit(selected, true).catch(() => {})}>Xác nhận hủy lịch</button>
        </> : <TaskEditor
          customer={customer} fromRecommendation
          task={{
            id: selected.target_task_id,
            title: selected.action,
            item_type: selected.activity_kind === 'callback' ? 'task' : 'appointment',
            starts_at: selected.starts_at,
            ends_at: selected.ends_at,
            location: selected.location,
            description: selected.vehicle ? `Dòng xe khách đề cập · ${selected.vehicle}` : '',
          }}
          onCancel={() => setSelected(null)}
          onSave={(changes) => commit(selected, true, changes)}
        />}
    </DetailDialog>}
  </section>;
}
