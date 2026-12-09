import { useEffect, useState } from 'react';
import { AlertTriangle, Check, ChevronRight, Clock3, MapPin, Plus, RefreshCw, Sparkles } from 'lucide-react';
import { salesCopilotApi } from '../../../api/salesCopilotApi';
import { ContextDrawerHost } from '../../../../../shared/components/WorkspacePrimitives';
import { leadStages, taskCounts, taskGroups } from './workspaceData';
import { defaultTaskWindow, formatDateTime, itemLabel, localInput, toUTC } from '../agenda/agendaData';
import { CustomerKnowledgeTool } from './CustomerKnowledgeTool';
import { TaskEditor } from './CreateTaskDialog';
import { useWorkspaceClock } from './useCustomerWorkspace';
import { ConversationSummary } from './ConversationIntelligence';

export function Activities({ customer, onSourceClick }) {
  return <section className="sw-activities"><h3>Lịch sử chăm sóc</h3>{!customer.events.length && <p className="sw-info-note">Chưa có mốc chăm sóc được lưu.</p>}<div className="sw-detail-timeline">{customer.events.map((event) => <div className="sw-activity" key={event.id}><small>{event.time}</small><strong>{event.text}</strong>{event.sourceMessageId ? <button type="button" className="sw-text-button" onClick={() => onSourceClick(event.sourceMessageId)}>Xem tin nguồn<ChevronRight size={12} /></button> : null}</div>)}</div></section>;
}

export function MessageTaskSuggestionsPanel({ customer, suggestionState, onDismiss, onSaveBatch }) {
  if (!suggestionState) return null;

  if (suggestionState.loading) {
    return <section className="sw-ai-task-suggestions is-loading" role="status">
      <div className="sw-ai-task-head">
        <strong><RefreshCw size={13} className="sw-spin" /> AI đang bóc tách công việc từ tin nhắn…</strong>
        <button type="button" className="sw-text-button" onClick={onDismiss}>Đóng</button>
      </div>
      {suggestionState.message?.content && <blockquote className="sw-ai-task-quote">“{suggestionState.message.content}”</blockquote>}
    </section>;
  }

  if (suggestionState.error || !suggestionState.tasks.length) {
    return <section className="sw-ai-task-suggestions">
      <div className="sw-ai-task-head">
        <strong><Sparkles size={13} /> Gợi ý công việc từ tin nhắn</strong>
        <button type="button" className="sw-text-button" onClick={onDismiss}>Đóng</button>
      </div>
      {suggestionState.error
        ? <p className="sw-error-banner" role="alert">{suggestionState.error}</p>
        : <p className="sw-info-note" role="status">Tin nhắn này chưa có đầu việc hoặc lịch hẹn cụ thể.</p>}
    </section>;
  }

  return <SuggestedTaskEditor key={suggestionState.message?.id} customer={customer}
    suggestionState={suggestionState} onDismiss={onDismiss} onSaveBatch={onSaveBatch} />;
}

function SuggestedTaskEditor({ customer, suggestionState, onDismiss, onSaveBatch }) {
  const raw = suggestionState.tasks || [];
  const [items, setItems] = useState(() => raw.map((task, index) => {
    const kind = task.item_type || 'task';
    const fallback = defaultTaskWindow(kind, index * 30);
    return {
      selected: true,
      title: task.title || '',
      item_type: kind,
      priority: task.priority || 'medium',
      start: localInput(task.starts_at) || (kind === 'appointment' ? '' : fallback.start),
      end: localInput(task.ends_at) || (kind === 'appointment' ? '' : fallback.end),
      scheduleNotice: task.schedule_notice,
      alternatives: task.alternatives || [],
      location: task.location || '',
      description: task.description || '',
      source_message_ids: task.source_message_ids || (suggestionState.message?.id ? [suggestionState.message.id] : []),
    };
  }));
  const [expandedIdx, setExpandedIdx] = useState(raw.length === 1 ? 0 : null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [conflicts, setConflicts] = useState([]);

  const selectedItems = items.filter((item) => item.selected);

  function updateItem(idx, patch) {
    setConflicts([]);
    setItems((prev) => prev.map((item, i) => i === idx ? { ...item, ...patch } : item));
  }

  async function handleSaveAll(forceOverlap = false) {
    if (!selectedItems.length || saving) return;
    for (const item of selectedItems) {
      if (!item.title.trim()) {
        setError('Tiêu đề công việc không được để trống.');
        return;
      }
      if (!item.start || !item.end || item.end <= item.start) {
        setError(`Mục "${item.title}": Cần chọn giờ bắt đầu và kết thúc hợp lệ để hiển thị trên thời khóa biểu.`);
        return;
      }
      if (item.item_type === 'appointment' && !item.location.trim()) {
        setError(`Lịch hẹn "${item.title}" cần có địa điểm.`);
        return;
      }
    }
    setSaving(true);
    setError('');
    try {
      const appointments = selectedItems.filter(item => item.item_type === 'appointment');
      for (const [index, item] of appointments.entries()) {
        if (appointments.slice(index + 1).some(other => item.start < other.end && item.end > other.start)) {
          throw new Error('Hai lịch hẹn đang chọn bị chồng lấn. Hãy đổi giờ trước khi lưu.');
        }
        try {
          await salesCopilotApi.checkAppointmentSlot({ starts_at: toUTC(item.start), ends_at: toUTC(item.end) });
        } catch (failure) {
          updateItem(items.indexOf(item), { scheduleNotice: failure.message, alternatives: failure.detail?.alternatives || [] });
          throw failure;
        }
      }
      if (!forceOverlap) {
        const foundConflicts = [];
        for (const item of selectedItems.filter(row => row.item_type !== 'appointment')) {
          try {
            const existing = await salesCopilotApi.getTaskOverlaps({
              starts_at: toUTC(item.start),
              ends_at: toUTC(item.end),
            });
            for (const ov of existing || []) {
              foundConflicts.push({
                newTitle: item.title,
                existingTitle: ov.title,
                starts_at: ov.starts_at,
                ends_at: ov.ends_at,
              });
            }
          } catch {
            // Ignore overlap check network failure and proceed
          }
        }
        for (let i = 0; i < selectedItems.length; i += 1) {
          for (let j = i + 1; j < selectedItems.length; j += 1) {
            const a = selectedItems[i];
            const b = selectedItems[j];
            if ((a.item_type !== 'appointment' || b.item_type !== 'appointment') && a.start < b.end && a.end > b.start) {
              foundConflicts.push({
                newTitle: a.title,
                existingTitle: `${b.title} (cùng đợt tạo)`,
                starts_at: toUTC(b.start),
                ends_at: toUTC(b.end),
              });
            }
          }
        }
        if (foundConflicts.length > 0) {
          setConflicts(foundConflicts);
          setSaving(false);
          return;
        }
      }

      const payloads = selectedItems.map((item) => ({
        title: item.title.trim(),
        item_type: item.item_type,
        priority: item.priority,
        starts_at: toUTC(item.start),
        ends_at: toUTC(item.end),
        location: item.location.trim(),
        description: item.description.trim(),
        source_message_ids: item.source_message_ids,
        customer_id: customer?.customerId,
      }));
      await onSaveBatch(payloads);
    } catch (failure) {
      setError(failure.message || 'Chưa lưu được công việc.');
      setSaving(false);
    }
  }

  return <section className="sw-ai-task-suggestions" aria-label="Gợi ý công việc từ tin nhắn">
    <div className="sw-ai-task-head">
      <strong><Sparkles size={13} /> AI gợi ý {items.length} việc từ tin nhắn</strong>
    </div>
    {suggestionState.message?.content && <blockquote className="sw-ai-task-quote">“{suggestionState.message.content}”</blockquote>}
    <div className="sw-ai-task-list">
      {items.map((item, idx) => {
        const isExpanded = expandedIdx === idx;
        return <article key={idx} className={`sw-ai-task-item ${item.selected ? 'is-selected' : ''}`}>
          <div className="sw-ai-task-item-top">
            <label className="sw-ai-task-selection">
              <input type="checkbox" checked={item.selected} disabled={saving} onChange={(e) => updateItem(idx, { selected: e.target.checked })} />
              <strong>{item.title || 'Chưa có tiêu đề'}</strong>
            </label>
            <button type="button" className="sw-secondary-button sw-ai-task-toggle" aria-expanded={isExpanded} onClick={() => setExpandedIdx(isExpanded ? null : idx)}>{isExpanded ? 'Thu gọn' : 'Sửa giờ / chi tiết'}</button>
          </div>
          <div className="sw-task-meta">
            <span><Clock3 size={12} />{item.start && item.end ? `${formatDateTime(toUTC(item.start))} – ${formatDateTime(toUTC(item.end))}` : 'Chưa xếp giờ cụ thể'}</span>
            <span>{item.item_type === 'appointment' ? 'Lịch hẹn' : 'Công việc'}</span>
            <span className={`sw-priority sw-priority-${item.priority}`}>{item.priority === 'high' ? 'Cao' : item.priority === 'medium' ? 'Trung bình' : 'Thấp'}</span>
          </div>
          {item.location && !isExpanded && <p className="sw-ai-task-sub"><MapPin size={11} /> {item.location}</p>}
          {item.description && !isExpanded && <p className="sw-task-description">{item.description}</p>}
          {isExpanded && (
            <fieldset className="sw-ai-task-edit-fields" disabled={saving} aria-label="Chi tiết công việc">
              <label>Tiêu đề *<input type="text" maxLength={200} value={item.title} onChange={(e) => updateItem(idx, { title: e.target.value })} /></label>
              <div className="sw-ai-task-row-2">
                <label>Loại mục<select value={item.item_type} onChange={(e) => updateItem(idx, { item_type: e.target.value })}><option value="task">Công việc</option><option value="appointment">Lịch hẹn</option></select></label>
                <label>Mức ưu tiên<select value={item.priority} onChange={(e) => updateItem(idx, { priority: e.target.value })}><option value="low">Thấp</option><option value="medium">Trung bình</option><option value="high">Cao</option></select></label>
              </div>
              <div className="sw-ai-task-row-2">
                <label>Bắt đầu *<input type="datetime-local" required value={item.start} onChange={(e) => updateItem(idx, { start: e.target.value })} /></label>
                <label>Kết thúc *<input type="datetime-local" required value={item.end} onChange={(e) => updateItem(idx, { end: e.target.value })} /></label>
              </div>
              {item.scheduleNotice && <p role="status">{item.scheduleNotice}</p>}
              {!!item.alternatives.length && <div className="sw-ai-task-actions">
                {item.alternatives.map(slot => <button className="sw-secondary-button" key={slot.starts_at} type="button"
                  onClick={() => updateItem(idx, { start: localInput(slot.starts_at), end: localInput(slot.ends_at),
                    alternatives: [], scheduleNotice: '' })}>{formatDateTime(slot.starts_at)}</button>)}
              </div>}
              <label>Địa điểm{item.item_type === 'appointment' ? ' *' : ''}<input type="text" maxLength={1000} value={item.location} onChange={(e) => updateItem(idx, { location: e.target.value })} /></label>
              <label>Ghi chú<textarea rows={2} maxLength={4000} value={item.description} onChange={(e) => updateItem(idx, { description: e.target.value })} /></label>
            </fieldset>
          )}
        </article>;
      })}
    </div>
    {conflicts.length > 0 && (
      <div className="sw-overlap-confirm-box" role="alert">
        <strong><AlertTriangle size={14} /> Khung giờ này đã có lịch trên Thời khóa biểu!</strong>
        <ul>
          {conflicts.map((c, i) => (
            <li key={i}>
              <strong>{c.newTitle}</strong> trùng giờ với: <strong>{c.existingTitle}</strong> ({formatDateTime(c.starts_at)} – {formatDateTime(c.ends_at, false)})
            </li>
          ))}
        </ul>
        <p>Bạn vẫn muốn thêm vào cùng khung giờ chứ?</p>
        <div className="sw-ai-task-actions">
          <button type="button" className="sw-secondary-button" disabled={saving} onClick={() => setConflicts([])}>Đổi giờ khác</button>
          <button type="button" className="sw-primary-button" disabled={saving} onClick={() => void handleSaveAll(true)}>{saving ? 'Đang lưu…' : 'Vẫn thêm vào lịch'}</button>
        </div>
      </div>
    )}
    {error && <p className="sw-error-banner" role="alert">{error}</p>}
    {!conflicts.length && (
      <div className="sw-ai-task-actions">
        <button type="button" className="sw-secondary-button" disabled={saving} onClick={onDismiss}>Hủy</button>
        <button type="button" className="sw-primary-button" disabled={saving || !selectedItems.length} onClick={() => void handleSaveAll(false)}>
          {saving ? 'Đang kiểm tra lịch…' : `Lưu ${selectedItems.length} việc đã chọn`}
        </button>
      </div>
    )}
  </section>;
}

function Tasks({ customer, onToggle, onCreate, busy, ownerId, creating, onCancelCreate, onSaveCreate, onEdit, onSourceClick, highlightedTaskId, suggestionState, onDismissSuggestions, onSaveSuggestedBatch }) {
  const now = useWorkspaceClock(); const counts = taskCounts(customer.tasks, now);
  const [editing, setEditing] = useState(null);
  const [actionError, setActionError] = useState('');
  useEffect(() => { if (highlightedTaskId) document.getElementById(`task-${highlightedTaskId}`)?.scrollIntoView({ block: 'center', behavior: 'smooth' }); }, [highlightedTaskId, customer.tasks]);
  return <div className="sw-tasks-content">
    {actionError && <p className="sw-error-banner" role="alert">{actionError}</p>}
    <MessageTaskSuggestionsPanel customer={customer} suggestionState={suggestionState} onDismiss={onDismissSuggestions} onSaveBatch={onSaveSuggestedBatch} />
    <div className="sw-inline-heading"><strong>{counts.pending} việc chưa hoàn thành</strong>{!creating && <button type="button" className="sw-secondary-button" onClick={onCreate}><Plus size={13} />Tạo việc</button>}</div>
    {counts.overdue > 0 && <p className="sw-freshness">{counts.overdue} việc cần cập nhật trạng thái.</p>}
    {creating && <TaskEditor customer={customer} onSave={onSaveCreate} onCancel={onCancelCreate} />}
    {!customer.tasks.length && !creating && !suggestionState && <div className="sw-empty"><Check size={24} /><strong>Chưa có công việc được lưu</strong></div>}
    {taskGroups(customer.tasks, now).filter((group) => group.tasks.length).map((group) => <section className="sw-task-group" key={group.id}><h3>{group.label} <span>({group.tasks.length})</span></h3>{group.tasks.map((task) => <div id={`task-${task.id}`} key={task.id} className={`sw-task-row ${task.completed ? 'is-completed' : ''} ${highlightedTaskId === task.id ? 'agenda-highlight-task' : ''}`}>
      {editing === task.id ? <TaskEditor task={task} customer={customer} onCancel={() => setEditing(null)} onSave={async (changes) => { await onEdit(task.id, changes); setEditing(null); }} /> : <>
        <label className="sw-task-check"><input aria-label={`${task.completed ? 'Mở lại' : 'Hoàn thành'}: ${task.title}`} type="checkbox" checked={task.completed} disabled={busy[task.id] || task.status === 'needs_review'} onChange={() => onToggle(task.id)} /><span>{task.completed && <Check size={12} />}</span><strong>{task.title}</strong></label>
        {task.description && <p className="sw-task-description">{task.description}</p>}
        <div className="sw-task-meta"><span><Clock3 size={12} />{task.starts_at ? `${formatDateTime(task.starts_at)} – ${formatDateTime(task.ends_at)}` : 'Cần xếp lịch'}</span><span>{itemLabel(task)}</span><span className={`sw-priority sw-priority-${task.priority}`}>{['high', 'urgent'].includes(task.priority) ? 'Cao' : task.priority === 'medium' ? 'Trung bình' : 'Thấp'}</span></div>
        <p className="sw-task-origin">{task.manual ? 'Thủ công' : 'AI đề xuất'} · Phụ trách: {task.ownerId === ownerId ? 'Bạn' : task.ownerId || 'Chưa phân công'}{task.status === 'needs_review' && ' · Cần duyệt'}</p>
        <div className="sw-task-actions">
          {task.sourceMessageIds.map((id, index) => (
            <button
              type="button"
              key={id}
              className="sw-task-btn sw-task-btn-source"
              onClick={() => onSourceClick(id)}
            >
              Tin nguồn {index + 1}
            </button>
          ))}
          <button
            type="button"
            className="sw-task-btn sw-task-btn-edit"
            onClick={() => setEditing(task.id)}
          >
            Sửa công việc
          </button>
          {task.status === "needs_review" && (
            <button
              type="button"
              className="sw-task-btn sw-task-btn-approve"
              disabled={busy[task.id]}
              onClick={() => setEditing(task.id)}
            >
              Duyệt và xếp lịch
            </button>
          )}
          <button
            type="button"
            className="sw-task-btn sw-task-btn-cancel"
            disabled={busy[task.id]}
            onClick={async () => {
              setActionError("");
              try {
                await onEdit(task.id, { status: "cancelled" });
              } catch (error) {
                setActionError(error.message);
              }
            }}
          >
            Hủy mục
          </button>
        </div>
      </>}
    </div>)}</section>)}
  </div>;
}

export function LeadStageEditor({ customer, busy, onSave }) {
  const [stage, setStage] = useState(leadStages.some((s) => s.id === customer.stageId) ? customer.stageId : "");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const lead = customer.lead || {};

  async function save(value) {
    setError("");
    try {
      await onSave(value, reason);
    } catch (failure) {
      setError(failure.message);
    }
  }

  const isSalesChosen = lead.stage_source === "sales";
  const stageSourceText = isSalesChosen
    ? "Sales đã chọn"
    : ["ai", "rules"].includes(lead.stage_source)
    ? "AI đề xuất"
    : "Chưa phân tích";

  return (
    <div className="sw-stage-editor">
      <div className="sw-stage-summary-card">
        <div className="sw-stage-summary-head">
          <span className={`sw-stage-source-badge ${isSalesChosen ? "is-sales" : "is-ai"}`}>
            {stageSourceText}
          </span>
          <strong className="sw-stage-name">{customer.stage || "Chưa phân loại"}</strong>
        </div>
        {lead.rationale && (
          <div className="sw-stage-info-row">
            <span className="sw-stage-info-label">Căn cứ:</span>
            <span className="sw-stage-info-val">{lead.rationale}</span>
          </div>
        )}
        {lead.override?.reason && (
          <div className="sw-stage-info-row">
            <span className="sw-stage-info-label">Ghi chú:</span>
            <span className="sw-stage-info-val">{lead.override.reason}</span>
          </div>
        )}
        {Array.isArray(lead.evidence) && lead.evidence.length > 0 && (
          <div className="sw-stage-evidence-list">
            {lead.evidence.map((e, i) => (
              <details key={i} className="sw-stage-evidence-item">
                <summary>Bằng chứng {i + 1}</summary>
                <blockquote>{e.quote}</blockquote>
              </details>
            ))}
          </div>
        )}
      </div>

      <form
        className="sw-stage-form"
        onSubmit={(event) => {
          event.preventDefault();
          void save(stage);
        }}
      >
        <div className="sw-form-group">
          <label htmlFor="sw-stage-select" className="sw-form-label">
            Giai đoạn bán hàng
          </label>
          <select
            id="sw-stage-select"
            className="sw-form-select"
            required
            value={stage}
            disabled={busy}
            onChange={(event) => setStage(event.target.value)}
          >
            <option value="" disabled>Chọn giai đoạn...</option>
            {leadStages.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        </div>

        <div className="sw-form-group">
          <label htmlFor="sw-stage-reason" className="sw-form-label">
            Lý do / bằng chứng {["won", "lost"].includes(stage) && <span className="sw-required">*</span>}
          </label>
          <textarea
            id="sw-stage-reason"
            className="sw-form-textarea"
            required={["won", "lost"].includes(stage)}
            rows={2}
            maxLength={400}
            placeholder="Nhập ghi chú hoặc lý do thay đổi..."
            value={reason}
            disabled={busy}
            onChange={(event) => setReason(event.target.value)}
          />
        </div>

        <p className="sw-stage-hint">
          Hệ thống ưu tiên giai đoạn do Sales chỉ định và không ghi đè tự động.
        </p>

        {error && (
          <p className="sw-stage-error" role="alert">
            {error}
          </p>
        )}

        <div className="sw-stage-footer-actions">
          {isSalesChosen && (
            <button
              type="button"
              className="sw-stage-revert-btn"
              disabled={busy}
              onClick={() => save(null)}
            >
              Dùng lại đề xuất AI
            </button>
          )}
          <button
            type="submit"
            className="sw-stage-submit-btn"
            disabled={busy || !stage}
          >
            {busy ? "Đang lưu…" : "Lưu giai đoạn"}
          </button>
        </div>
      </form>
    </div>
  );
}

export function CustomerToolsDrawer({ onOpenDocument, type, customer, onClose, onSourceClick, onToggleTask, onCreateTask, taskBusy, knowledge, onSearch, onLoadHistory, onQueryChange, ownerId, onEditTask, onConfirmFact, creatingTask, onCancelCreate, onCreate, highlightedTaskId, onAnalyze, analyzing, analysisChanges, onShowTool, suggestionState, onDismissSuggestions, onSaveSuggestedBatch }) {
  const title = { profile: 'Bối cảnh khách hàng', activities: 'Mốc chăm sóc', tasks: 'Công việc', copilot: 'Trợ lý Copilot', summary: 'Bối cảnh khách hàng' }[type];
  return <ContextDrawerHost title={title} onClose={onClose}>
    {['summary', 'profile'].includes(type) && <ConversationSummary customer={customer} onAnalyze={onAnalyze} analyzing={analyzing} changes={analysisChanges} onSourceClick={onSourceClick} onConfirmFact={onConfirmFact} onHistory={() => onShowTool('activities')} />}
    {type === 'activities' && <Activities customer={customer} onSourceClick={onSourceClick} />}
    {type === 'tasks' && <Tasks customer={customer} onToggle={onToggleTask} onCreate={onCreateTask} busy={taskBusy} ownerId={ownerId} creating={creatingTask} onCancelCreate={onCancelCreate} onSaveCreate={onCreate} onEdit={onEditTask} onSourceClick={onSourceClick} highlightedTaskId={highlightedTaskId} suggestionState={suggestionState} onDismissSuggestions={onDismissSuggestions} onSaveSuggestedBatch={onSaveSuggestedBatch} />}
    {type === 'copilot' && <CustomerKnowledgeTool onOpenDocument={onOpenDocument} lookup={knowledge} onSearch={onSearch} onLoadHistory={onLoadHistory} onQueryChange={onQueryChange} />}
  </ContextDrawerHost>;
}

