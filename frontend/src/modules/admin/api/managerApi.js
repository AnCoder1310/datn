import { request } from "../../../shared/api/client";

const availability = id => `/sales-copilot/manager/advisors/${encodeURIComponent(id)}/availability`;

export const managerApi = {
  getKnowledgeIndex: () => request('/copilot/admin/knowledge', { timeout: 30000 }),
  getKnowledgeDocument: id => request(`/copilot/admin/knowledge/${encodeURIComponent(id)}`),
  getKnowledgeProposals: () => request('/copilot/admin/knowledge-proposals'),
  getKnowledgeProposal: id => request(`/copilot/admin/knowledge-proposals/${encodeURIComponent(id)}`),
  saveKnowledgeProposal: (id, payload) => request(
    '/copilot/admin/knowledge-proposals' + (id ? `/${encodeURIComponent(id)}` : ''),
    { method: id ? 'PUT' : 'POST', body: JSON.stringify(payload) },
  ),
  reviewKnowledgeProposal: (id, payload) => request(`/copilot/admin/knowledge-proposals/${encodeURIComponent(id)}/review`, {
    method: 'POST', body: JSON.stringify(payload),
  }),
  publishKnowledgeProposal: (id, revision) => request(`/copilot/admin/knowledge-proposals/${encodeURIComponent(id)}/publish`, {
    method: 'POST', body: JSON.stringify({ revision }), timeout: 180000,
  }),
  getTrainingPlans: () => request('/manager/training-plans'),
  saveTrainingPlan: (id, payload) => request(id ? `/manager/training-plans/${encodeURIComponent(id)}` : '/manager/training-plans', {
    method: id ? 'PUT' : 'POST', body: JSON.stringify(payload),
  }),
  archiveTrainingPlan: id => request(`/manager/training-plans/${encodeURIComponent(id)}/archive`, { method: 'POST' }),
  getShowroomManagers: () => request('/auth/showroom-managers'),
  createShowroomManager: data => request('/auth/showroom-managers', {
    method: 'POST', body: JSON.stringify(data),
  }),
  saveShowroomManagerScope: (id, showroomIds) => request(`/auth/showroom-managers/${encodeURIComponent(id)}/scope`, {
    method: 'PUT', body: JSON.stringify({ showroom_ids: showroomIds }),
  }),
  scopedShowrooms: () => request('/sales-copilot/showroom-manager/showrooms'),
  scopedCustomers: (id, { page, pageSize, search }) => request(
    `/sales-copilot/showroom-manager/showrooms/${encodeURIComponent(id)}/customers?${
      new URLSearchParams({ page, page_size: pageSize, q: search })}`,
  ),
  saveScopedCustomer: (id, data) => request(`/sales-copilot/showroom-manager/customers/${encodeURIComponent(id)}`, {
    method: 'PATCH', body: JSON.stringify(data),
  }),
  createScopedCustomer: data => request('/sales-copilot/showroom-manager/customers', {
    method: 'POST', body: JSON.stringify(data),
  }),
  setCustomerAccountActive(customerId, active) {
    return request(`/sales-copilot/manager/customers/${encodeURIComponent(customerId)}/account-status`, {
      method: 'PATCH', body: JSON.stringify({ active }),
    });
  },
  getShowrooms() {
    return request('/sales-copilot/manager/showrooms');
  },
  getCustomers({ page, pageSize, search, filters }) {
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize), q: search });
    for (const key of ['showroom_id', 'advisor_id', 'profile_source']) {
      if (filters[key]) params.set(key, filters[key]);
    }
    return request(`/sales-copilot/manager/customers?${params}`);
  },
  createCustomer(data) {
    return request('/sales-copilot/manager/customers', { method: 'POST', body: JSON.stringify(data) });
  },
  updateCustomer(id, data) {
    return request(`/sales-copilot/manager/customers/${encodeURIComponent(id)}`, {
      method: 'PATCH', body: JSON.stringify(data),
    });
  },
  getTransferOptions(id) {
    return request(`/sales-copilot/manager/customers/${encodeURIComponent(id)}/transfer-options`);
  },
  getShowroom(showroomId, { page, pageSize, search }) {
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize), q: search || '' });
    return request(`/sales-copilot/manager/showrooms/${encodeURIComponent(showroomId)}?${params}`);
  },
  deleteShowroom(showroomId) {
    return request(`/sales-copilot/manager/showrooms/${encodeURIComponent(showroomId)}`, { method: 'DELETE' });
  },
  reviewShowroomAssignment(showroomId) {
    return request(`/sales-copilot/manager/showrooms/${encodeURIComponent(showroomId)}/review-assignment`, { method: 'POST' });
  },
  moveWaitingCustomer(customerId, showroomId) {
    return request(`/sales-copilot/manager/assignment-queue/${encodeURIComponent(customerId)}/showroom`, {
      method: 'PATCH', body: JSON.stringify({ showroom_id: showroomId }),
    });
  },
  saveShowroom(showroomId, data) {
    const base = '/sales-copilot/manager/showrooms';
    return request(showroomId ? `${base}/${encodeURIComponent(showroomId)}` : base, {
      method: showroomId ? 'PUT' : 'POST', body: JSON.stringify(data),
    });
  },

  getAssignmentOverview({ page = 1, pageSize = 50, search, sort, filters = {} } = {}) {
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize), order: sort?.order || 'asc' });
    if (search) params.set('q', search);
    if (filters.showroom_id) params.set('showroom_id', filters.showroom_id);
    return request(`/sales-copilot/manager/assignment-overview?${params}`);
  },

  saveAdvisorIntake(advisorId, data) {
    return request(`/sales-copilot/manager/advisors/${encodeURIComponent(advisorId)}/intake`, {
      method: 'PUT', body: JSON.stringify(data),
    });
  },

  assignWaitingCustomer(customerId, advisorId = null) {
    return request(`/sales-copilot/manager/assignment-queue/${encodeURIComponent(customerId)}/assign`, {
      method: 'POST', body: JSON.stringify({ advisor_id: advisorId }),
    });
  },

  getAssignmentHistory(customerId) {
    return request(`/sales-copilot/manager/customers/${encodeURIComponent(customerId)}/assignment-history`);
  },

  createAdvisor({ username, displayName, password, showroomIds = [] }) {
    return request('/auth/advisors', {
      method: 'POST',
      body: JSON.stringify({ username, display_name: displayName, password, showroom_ids: showroomIds }),
    });
  },

  renameAdvisor(advisorId, displayName) {
    return request(`/auth/advisors/${encodeURIComponent(advisorId)}`, {
      method: 'PATCH', body: JSON.stringify({ display_name: displayName }),
    });
  },

  getAdvisorAccounts() {
    return request('/auth/advisors');
  },

  setAdvisorActive(id, active) {
    return request(`/auth/advisors/${encodeURIComponent(id)}/status`, {
      method: 'PATCH', body: JSON.stringify({ active }),
    });
  },

  getAvailability(id) {
    return request(availability(id));
  },

  saveAvailability(id, type, itemId, values) {
    const path = `${availability(id)}/${type}`;
    return request(itemId ? `${path}/${encodeURIComponent(itemId)}` : path, {
      method: values ? (itemId ? 'PUT' : 'POST') : 'DELETE',
      ...(values && { body: JSON.stringify(values) }),
    });
  },

  getReviewQueue() {
    return request("/manager/reviews");
  },

  getAttempts({ advisorId = '', scenarioId = '', limit = 20, offset = 0 } = {}) {
    const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (advisorId.trim()) params.set('advisor_id', advisorId.trim());
    if (scenarioId.trim()) params.set('scenario_id', scenarioId.trim());
    return request(`/manager/attempts?${params}`);
  },

  getReviewDetail(sessionId) {
    return request(`/manager/reviews/${encodeURIComponent(sessionId)}`);
  },

  getVoiceUsage(sessionId) {
    return request(`/manager/reviews/${encodeURIComponent(sessionId)}/voice/usage`);
  },

  approveReview(sessionId, decision) {
    return request(`/manager/reviews/${encodeURIComponent(sessionId)}`, {
      method: "PATCH",
      body: JSON.stringify(decision),
    });
  },

  getDashboard(weeks = 8) {
    return request(`/manager/dashboard?weeks=${encodeURIComponent(weeks)}`);
  },

  getTodos() {
    return request('/manager/todos');
  },

  createTodo(text) {
    return request('/manager/todos', {
      method: 'POST',
      body: JSON.stringify({ text }),
    });
  },

  setTodoDone(id, done) {
    return request(`/manager/todos/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ done }),
    });
  },

  getManagerHistory({ advisorId, scenarioId, limit = 50, offset = 0 } = {}) {
    const params = new URLSearchParams();
    if (advisorId) params.set("advisor_id", advisorId);
    if (scenarioId) params.set("scenario_id", scenarioId);
    if (limit) params.set("limit", String(limit));
    if (offset) params.set("offset", String(offset));
    const qs = params.toString();
    return request(`/manager/attempts${qs ? "?" + qs : ""}`);
  },

  getAttemptPage({ search, filters, sort, page, pageSize }) {
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize), order: sort.order });
    if (search) params.set('q', search);
    for (const key of ['advisor_id', 'scenario_id', 'status']) {
      if (filters[key]) params.set(key, filters[key]);
    }
    return request(`/manager/attempts/page?${params}`);
  },

  getAdvisors() {
    return request('/manager/advisors');
  },

  getAssignments() {
    return request('/manager/assignments');
  },

  createAssignment(payload) {
    return request('/manager/assignments', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  generateScenario(prompt, difficulty = 'Medium') {
    return request('/manager/scenarios/generate', {
      method: 'POST',
      body: JSON.stringify({ prompt, difficulty }),
      // LLM generation is slow; backend caps it at ~75s then falls back to a template.
      timeout: 100000,
    });
  },

  createScenario(scenario) {
    return request('/manager/scenarios', {
      method: 'POST',
      body: JSON.stringify(scenario),
    });
  },

  getAuditLogs({ page = 1, pageSize = 50, action, dateFrom, dateTo, search, order = 'desc' } = {}) {
    const params = new URLSearchParams({ page: String(page), pageSize: String(pageSize), order });
    if (search) params.set('q', search);
    if (action) params.set('action', action);
    if (dateFrom) params.set('dateFrom', dateFrom);
    if (dateTo) params.set('dateTo', dateTo);
    return request(`/manager/audit-logs?${params}`);
  },

  getDealDiagnostic(sessionId) {
    return request(`/manager/reviews/${encodeURIComponent(sessionId)}/diagnostic`);
  },

  deleteScenario(scenarioId) {
    return request(`/manager/scenarios/${encodeURIComponent(scenarioId)}`, {
      method: "DELETE",
    });
  },

  getScenarios() {
    return request("/practice/scenarios");
  },
};
