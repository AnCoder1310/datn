import { customerConcernItems, customerIntelligence } from './customerIntelligence.js';

const stageLabels = {
  new: ['Mới liên hệ', 'gray'],
  discovery: ['Tìm hiểu nhu cầu', 'blue'],
  qualified: ['Đang tư vấn', 'blue'],
  considering: ['Đang cân nhắc', 'amber'],
  negotiating: ['Đang đàm phán', 'purple'],
  deposit_process: ['Chuẩn bị đặt cọc', 'amber'],
  won: ['Đã ký hợp đồng', 'green'],
  lost: ['Ngừng chăm sóc', 'gray'],
};
export const leadStages = Object.entries(stageLabels).map(([id, [label]]) => ({ id, label }));

export function timestamp(value) {
  if (!value) return NaN;
  // Older API records use naive UTC timestamps.
  const normalized = /^\d{4}-\d{2}-\d{2}T/.test(value) && !/(Z|[+-]\d{2}:\d{2})$/i.test(value) ? `${value}Z` : value;
  return new Date(normalized).getTime();
}

export function displayDateTime(value) {
  const time = timestamp(value);
  return Number.isFinite(time) ? new Date(time).toLocaleString('vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'Asia/Ho_Chi_Minh' }) : 'Chưa cập nhật';
}

export function taskCounts(tasks, now = Date.now()) {
  const pending = tasks.filter((task) => !task.completed && !['completed', 'cancelled'].includes(task.status));
  return { pending: pending.length, overdue: pending.filter((task) => task.status !== 'needs_review' && timestamp(task.ends_at || task.due_at) <= now).length };
}

export function appendDraft(value, draft) {
  return value.trim() ? `${value.trimEnd()}\n\n${draft}` : draft;
}
const palette = ['blue', 'purple', 'teal', 'pink', 'peach', 'lavender'];

export function normalizeSearch(value) {
  return value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D').toLowerCase();
}

export function filterCustomers(customers, query = '', filter = 'all', sort = 'recent') {
  const search = normalizeSearch(query.trim());

  const filtered = customers.filter((customer) => {
    let matchesStatus;
    if (filter === 'attention') {
      matchesStatus = Boolean(customer.attention);
    } else if (filter === 'today') {
      matchesStatus = customer.dueToday || customer.attention;
    } else if (filter === 'active' || filter === 'caring') {
      matchesStatus = ['new', 'discovery', 'qualified', 'considering', 'negotiating', 'deposit_process'].includes(customer.stageId);
    } else if (filter === 'won') {
      matchesStatus = customer.stageId === 'won';
    } else if (filter === 'lost') {
      matchesStatus = customer.stageId === 'lost';
    } else {
      matchesStatus = true;
    }
    return matchesStatus && (!search || normalizeSearch(`${customer.name} ${customer.model} ${customer.phone}`).includes(search));
  });

  return filtered.sort((a, b) => {
    if (sort === 'urgency') {
      if (a.attention !== b.attention) return a.attention ? -1 : 1;
      if (a.attention && b.attention && (a.attentionRank || 0) !== (b.attentionRank || 0)) {
        return (b.attentionRank || 0) - (a.attentionRank || 0);
      }
      if (a.attention && b.attention && a.lastMessageAt && b.lastMessageAt) {
        return timestamp(a.lastMessageAt) - timestamp(b.lastMessageAt);
      }
      return (timestamp(b.lastMessageAt || b.updatedAt) || 0) - (timestamp(a.lastMessageAt || a.updatedAt) || 0);
    }
    if (sort === 'waiting') {
      const waitA = timestamp(a.waitingSince) || Infinity;
      const waitB = timestamp(b.waitingSince) || Infinity;
      return waitA === waitB ? 0 : waitA - waitB;
    }
    if (sort === 'recent') {
      return (timestamp(b.lastMessageAt) || 0) - (timestamp(a.lastMessageAt) || 0);
    }
    if (sort === 'deadline') {
      const minDueA = timestamp(a.nextDueAt) || Infinity;
      const minDueB = timestamp(b.nextDueAt) || Infinity;
      return minDueA === minDueB ? 0 : minDueA - minDueB;
    }
    return 0;
  });
}

export function displayTime(value) {
  if (!value) return '';
  const date = new Date(timestamp(value));
  return Number.isNaN(date.getTime()) ? value : date.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' });
}

function localDate(value) {
  const date = new Date(timestamp(value));
  if (!value || Number.isNaN(date.getTime())) return '';
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

export function toWorkspaceMessage(message) {
  const cleanContent = String(message.content || '').replace(/^\[Mẫu\]\s*/i, '').trim();
  return { id: message.id, seq: message.seq, role: message.sender_role, content: cleanContent, time: displayTime(message.sent_at), date: localDate(message.sent_at), sentAt: message.sent_at };
}

export function toWorkspaceTask(task) {
  return { ...task, completed: task.status === 'completed', ownerId: task.owner_sales_id, manual: task.task_type === 'manual_follow_up', sourceMessageIds: task.source_message_ids || [] };
}

export function taskGroups(tasks, now = Date.now()) {
  return [
    ['live', 'Đang diễn ra', (task) => !task.completed && task.status !== 'needs_review' && timestamp(task.starts_at) <= now && timestamp(task.ends_at) > now],
    ['upcoming', 'Sắp diễn ra', (task) => !task.completed && task.status !== 'needs_review' && timestamp(task.starts_at) > now],
    ['overdue', 'Cần cập nhật trạng thái', (task) => !task.completed && task.status !== 'needs_review' && timestamp(task.ends_at || task.due_at) <= now],
    ['unscheduled', 'Cần xếp lịch', (task) => !task.completed && task.status !== 'needs_review' && !Number.isFinite(timestamp(task.starts_at))],
    ['review', 'Cần duyệt', (task) => task.status === 'needs_review'],
    ['completed', 'Hoàn thành', (task) => task.completed],
  ].map(([id, label, matches]) => ({ id, label, tasks: tasks.filter((task) => task.status !== 'cancelled' && matches(task)) }));
}

export function mergeMessages(existing, incoming) {
  return [...new Map([...existing, ...incoming].map((message) => [message.id, message])).values()].sort((a, b) => a.seq - b.seq);
}

export function formatMoney(value) {
  if (value === null || value === undefined || value === '') return '';
  return `${Number(value).toLocaleString('vi-VN')} ₫`;
}

/** Adapt API state without substituting synthetic messages or inferred financial facts. */
export function toWorkspaceCustomer(item, detail, savedDraft, index = 0, now = Date.now()) {
  const profile = detail?.profile || {};
  const rawName = detail?.customer_name || item.customer_name || 'Khách hàng';
  const name = String(rawName).replace(/^\[Mẫu\]\s*/i, '').trim();
  const models = profile.interested_models?.length ? profile.interested_models : item.interested_models || [];
  const model = models.join(', ') || item.model || '';
  const stageId = detail?.lead_status?.stage || item.lead_stage || item.stage || 'new';
  const [stage = 'Mới liên hệ', tone = 'gray'] = stageLabels[stageId] || [];
  const messages = (detail?.messages || []).map(toWorkspaceMessage);
  // Source messages that are not visible in the thread must not be clickable.
  // When total messages is known, paginated messages may not contain every valid message yet, but clicking should still load and reveal the source.
  // Before thread history is loaded, unconfirmed messages are unverified.
  const validSources = new Set(messages.map((message) => message.id));
  const sourceAllowed = (id) => id && (detail?.message_total !== undefined || validSources.has(id));
  const intelligence = customerIntelligence(detail?.memory, profile, sourceAllowed);
  const concerns = customerConcernItems(intelligence,
    [...(profile.objections_and_concerns || []), ...(item.objections || [])],
    [...(profile.unresolved_questions || []), ...(detail?.memory?.pending_items || [])]);
  const mentionedModels = new Map();
  if (!model) {
    for (const message of [...messages].reverse()) {
      if (message.role !== 'customer') continue;
      for (const match of message.content.matchAll(/\bVF[\s-]*([356789]|Wild)\b/gi)) {
        const modelName = `VF ${match[1].toLowerCase() === 'wild' ? 'Wild' : match[1]}`;
        if (!mentionedModels.has(modelName)) mentionedModels.set(modelName, message.id);
      }
    }
  }
  const updatedAt = detail?.last_analyzed_at || detail?.memory?.updated_at || item.last_analyzed_at;
  const primaryModel = models[0]?.match(/VF\s*([3-9]|Wild)/i)?.[1] || item.model?.match(/VF\s*([3-9]|Wild)/i)?.[1] || '';
  const tasks = (detail?.tasks || []).filter((task) => task.status !== 'cancelled').map(toWorkspaceTask);
  const throughSeq = detail?.memory?.analyzed_through_seq;
  const lastSeq = detail?.last_message_seq ?? item.last_message_seq ?? messages.at(-1)?.seq ?? 0;
  const pendingAnalysis = detail
    ? (Number.isInteger(throughSeq)
      ? Math.max(0, lastSeq - throughSeq)
      : updatedAt ? messages.filter((message) => timestamp(message.sentAt) > timestamp(updatedAt)).length : detail?.message_total ?? messages.length)
    : (item.pending_analysis_count ?? (item.analysis_version ? 0 : item.message_total ?? 0));
  const lastHumanRole = messages.findLast((message) => message.role === 'customer' || message.role === 'sales')?.role
    ?? detail?.last_human_sender_role;
  const canSuggestReply = lastHumanRole === 'customer';
  const latestLoaded = messages.at(-1);
  // A realtime inbox refresh can be newer than the cached thread.
  const useLoadedPreview = latestLoaded && (
    !item.last_message_at || timestamp(latestLoaded.sentAt) >= timestamp(item.last_message_at)
  );
  const lastMessageAt = useLoadedPreview ? latestLoaded.sentAt : item.last_message_at;
  const lastMessageRole = useLoadedPreview ? latestLoaded.role : item.last_sender_role;
  const preview = useLoadedPreview ? latestLoaded.content : item.last_message;
  const isOpen = !['won', 'lost'].includes(stageId);
  const waiting = isOpen && (lastHumanRole || item.last_sender_role) === 'customer';
  const overdue = isOpen && (item.important_overdue_count > 0 || tasks.some((task) =>
    !task.completed && task.status !== 'needs_review' && ['high', 'urgent'].includes(task.priority)
    && timestamp(task.ends_at || task.due_at) <= now));
  const inactive = isOpen && now - timestamp(lastMessageAt) >= 7 * 24 * 60 * 60 * 1000;
  const draftSeq = savedDraft?.based_on_message_seq;
  const draftContextKnown = savedDraft?.reply_version === 2 && Number.isInteger(draftSeq);
  const draftStale = Boolean(savedDraft && (!draftContextKnown || lastSeq > draftSeq || !canSuggestReply));
  const timeline = detail?.memory?.stage ? (detail.milestones || []).map((m) => ({
    title: m.action, event_type: m.event_type, occurred_at: m.occurred_at || m.created_at,
    source_message_id: m.evidence?.[0]?.message_id || m.source_message_ids?.[0],
  })) : (detail?.memory?.timeline || []);
  const timelineEntries = detail?.activities ? [
    ...timeline,
    ...detail.activities.map((activity) => {
      const previousStage = stageLabels[activity.previous_stage]?.[0];
      const newStage = stageLabels[activity.stage]?.[0];
      const taskAction = { cancelled: 'Đã hủy', completed: 'Đã hoàn thành' }[activity.status] || 'Đã cập nhật';
      const labels = {
        created: 'Hồ sơ khách được tạo',
        note: `Ghi chú nội bộ · ${activity.text}`,
        test_drive_requested: `Yêu cầu lái thử ${activity.model} · ${activity.location}`,
        assignment: 'Đã bàn giao khách cho tư vấn viên khác',
        lead_stage: newStage ? [previousStage, newStage].filter(Boolean).join(' → ') : 'Dùng lại giai đoạn AI đề xuất',
        appointment: `${taskAction} lịch hẹn · ${activity.title}`,
        task: `${taskAction} công việc · ${activity.title}`,
      };
      return { id: activity.id, occurred_at: activity.occurred_at, description: [labels[activity.kind], activity.reason].filter(Boolean).join(' · '),
        event_type: activity.kind, actor_id: activity.actor_id, source_message_id: activity.source_message_id };
    }),
    ...(detail.tasks || []).map((task) => ({
      id: task.id, occurred_at: task.created_at,
      description: `${task.item_type === 'appointment' ? 'Đã tạo lịch hẹn' : 'Đã tạo công việc'} · ${task.title}`,
      event_type: task.item_type, source_message_id: task.source_message_ids?.[0],
    })),
    ...(detail.messages || []).filter((message) => ['customer', 'sales'].includes(message.sender_role)).map((message) => ({
      id: message.id, occurred_at: message.sent_at,
      description: `${message.sender_role === 'customer' ? 'Khách nhắn' : 'Tư vấn viên nhắn'} · ${message.content.slice(0, 140)}`,
      event_type: 'message', source_message_id: message.id,
    })),
  ].sort((a, b) => (timestamp(b.occurred_at) || 0) - (timestamp(a.occurred_at) || 0)).slice(0, 50) : timeline;
  const events = timelineEntries.map((event, eventIndex) => ({
    id: event.id || `${item.conversation_id}-event-${eventIndex}`, time: displayDateTime(event.occurred_at), text: event.description || event.title,
    type: event.event_type || 'general',
    tone: ['amber', 'blue', 'green', 'gray'][eventIndex % 4], sourceMessageId: sourceAllowed(event.source_message_id) ? event.source_message_id : null,
  }));

  const chargingConditionLabel = {
    home_ground: 'Sạc tại nhà riêng (gara/sân)',
    public_charger: 'Trạm sạc công cộng V-GREEN',
    apartment: 'Chung cư (chưa trạm riêng)',
  }[profile.charging_condition] || profile.charging_condition || item.charging_condition || 'Chưa khảo sát';

  return {
    id: item.conversation_id, customerId: item.customer_id, name,
    linkedCustomer: Boolean(detail?.linked_customer), unreadCount: item.unread_count || 0,
    initials: name.split(/\s+/).filter(Boolean).at(-1)?.charAt(0) || 'K', color: palette[index % palette.length],
    model, primaryModel, image: primaryModel ? `/vehicles/vf-${primaryModel.toLowerCase()}.jpg` : null, segment: 'Thông tin sản phẩm',
    budget: profile.budget_notes || formatMoney(profile.budget_vnd) || item.budget_notes || formatMoney(item.budget_vnd) || 'Chưa xác định',
    deposit: formatMoney(profile.down_payment_vnd), payment: ({ cash: 'Trả thẳng', installment: 'Trả góp', mixed: 'Kết hợp' })[profile.payment_method] || profile.payment_method || 'Chưa xác định',
    location: detail?.customer_location || item.location || 'Chưa cập nhật', phone: item.phone || 'Chưa cập nhật',
    stageId, stage, tone,
    attention: waiting || overdue || inactive,
    attentionRank: waiting ? 3 : overdue ? 2 : inactive ? 1 : 0,
    attentionReason: waiting ? 'Khách đang chờ phản hồi' : overdue ? 'Công việc quan trọng quá hạn' : inactive ? 'Chưa có trao đổi trong 7 ngày' : '',
    lastMessageAt, dueToday: item.due_today_count > 0, nextDueAt: item.next_due_at,
    preview: String(preview || 'Chưa có tin nhắn').replace(/^\[Mẫu\]\s*/i, '').trim(),
    time: displayTime(updatedAt), lastMessageTime: displayTime(lastMessageAt), lastMessageRole,
    messages, messageTotal: detail?.message_total ?? item.message_total ?? messages.length, nextBeforeSeq: detail?.next_before_seq, tasks, profile, analysisVersion: detail?.analysis_version ?? item.analysis_version ?? 0,
    summary: detail?.memory?.quick_summary || '', draft: savedDraft?.text || '',
    intelligence,
    mentionedModels: [...mentionedModels].map(([name, sourceMessageId]) => ({ name, sourceMessageId })),
    usage: profile.usage_purpose || 'Chưa rõ nhu cầu', updatedAt, pendingAnalysis,
    requiresReanalysis: Boolean(detail?.requires_reanalysis ?? item.requires_reanalysis),
    pendingItems: detail?.memory?.pending_items || [], promises: detail?.memory?.key_promises || [],
    consultationProgress: {
      summary: detail?.memory?.detailed_summary || '',
      consultedTopics: events.filter((event) => event.type === 'consulted'),
      resolvedIssues: events.filter((event) => event.type === 'resolved' && event.sourceMessageId),
      openQuestions: [...new Set([...(detail?.memory?.pending_items || []), ...(profile.unresolved_questions || [])])],
    },
    concerns: concerns.map(concern => concern.text), concernItems: concerns,
    chargingCondition: chargingConditionLabel,
    purchaseTimeline: profile.purchase_timeline || item.purchase_timeline || 'Chưa xác định',
    competitorModels: profile.competitor_models || item.competitor_models || [],
    maxMonthlyPayment: formatMoney(profile.max_monthly_payment_vnd),
    loanTermYears: profile.loan_term_years ? `${profile.loan_term_years} năm` : '',
    waitingSince: waiting ? item.waiting_since || detail?.waiting_since || lastMessageAt : null,
    unresolvedQuestions: profile.unresolved_questions || [],
    buyingSignals: profile.buying_signals || [],
    facts: (profile.facts || []).map((fact) => ({ ...fact, source_message_ids: (fact.source_message_ids || []).filter(sourceAllowed) })),
    lead: detail?.lead_status || {},
    draftId: savedDraft?.draft_id, draftGeneratedAt: savedDraft?.generated_at,
    canSuggestReply, draftStale, draftContext: savedDraft?.context_trigger || '', draftSources: savedDraft?.sources || [],
    draftContextKnown,
    events,
    documents: [], loaded: Boolean(detail),
  };
}
