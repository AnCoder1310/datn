import { History } from "lucide-react";
import { ManagerPageHeading } from "./ManagerPageHeading";
import "./managerContent.css";
import { useMemo, useState } from "react";
import { managerApi } from "../api/managerApi";
import { scenarioApi } from '../../../shared/api/scenarioApi';
import { useLiveEvent } from '../../../shared/realtime/useLiveEvent';
import { useLoad } from "../../../shared/hooks/useLoad";
import { fmtScore } from "../../../shared/utils/scoreFormat";
import { TableAccount } from "../../../shared/components/common/tablePreferences.js";
import { ManagerLayout } from "../layout/ManagerSidebar";
import { ManagerReviewModal } from "./ManagerReviewModal";
import { ManagerAssignmentsView } from "./ManagerAssignmentsView";
import { ManagerAccountsView } from "./ManagerAccountsView";
import { ManagerScenariosView } from "./ManagerScenariosView";
import { ManagerAuditView } from "./ManagerAuditView";
import { ManagerShowroomsView } from "./ManagerShowroomsView";
import { ManagerKnowledgeView } from "./ManagerKnowledgeView";
import { DataTable } from "../../../shared/components/common/DataTable";
import { useTableQuery } from "../../../shared/components/common/useTableQuery";
import { ManagerDashboard } from "./ManagerDashboard";
import "./managerDashboard.css";

const byOldest = (a, b) => new Date(a.completed_at || 0) - new Date(b.completed_at || 0);

function formatDate(value) {
  return value ? new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" }).format(new Date(value)) : "—";
}

function statusLabel(attempt) {
  if (attempt.review_status === "manager_approved") return "Đã duyệt";
  if (attempt.evaluation_status === "failed") return "Chấm điểm thất bại";
  if (attempt.evaluation_status === "pending") return "Đang chấm điểm";
  return "Chờ duyệt";
}

function HistoryTable({ advisorNames, scenarioNames, onOpenReview, refreshToken }) {
  const controls = useTableQuery({ defaultSort: { id: 'completed', order: 'desc' } });
  const { query } = controls;
  const load = useLoad(() => managerApi.getAttemptPage(query), JSON.stringify([query, refreshToken]), 'Không thể tải lịch sử luyện tập.');
  const statuses = [{ value: 'approved', label: 'Đã duyệt' }, { value: 'pending', label: 'Chờ duyệt' },
    { value: 'failed', label: 'Chấm điểm thất bại' }];
  const options = items => Object.entries(items).map(([value, label]) => ({ value, label }));
  const name = attempt => advisorNames[attempt.advisor_id] || attempt.advisor_id;
  const columns = [
    { id: 'advisor', label: 'Tư vấn viên', required: true, value: name },
    { id: 'scenario', label: 'Kịch bản', value: row => scenarioNames[row.scenario_id] || row.scenario_id },
    { id: 'completed', label: 'Hoàn thành', sortable: true, value: row => formatDate(row.completed_at) },
    { id: 'status', label: 'Trạng thái', value: statusLabel, render: row => {
      const tone = row.review_status === 'manager_approved' ? 'success' : row.evaluation_status === 'failed' ? 'danger'
        : row.evaluation_status === 'pending' ? 'info' : 'warning';
      return <span className="ui-status-badge" data-tone={tone}>{statusLabel(row)}</span>;
    } },
    { id: 'score', label: 'Điểm', render: row => {
      const score = row.approved_score ?? row.ai_score;
      return score == null ? '—' : `${row.approved_score == null ? 'AI ' : ''}${fmtScore(score)} / 3`;
    } },
    { id: 'session', label: 'Mã phiên', hidden: true, value: row => row.session_id },
    { id: 'action', label: 'Thao tác', required: true,
      render: row => <button type="button" aria-label={`Xem bài của ${name(row)}`} onClick={() => onOpenReview(row.session_id)}>
        {row.evaluation_status === 'complete' && row.review_status !== 'manager_approved' ? 'Duyệt' : 'Xem'}
      </button> },
  ];
  return <section className="md-panel manager-directory">
    <DataTable id="training-history" title="Lịch sử luyện tập toàn đội" columns={columns} rowKey={row => row.session_id}
      rows={load.data?.items} searchLabel="Tìm tư vấn viên, kịch bản hoặc mã phiên…"
      status={load.isRefreshing ? 'loading' : load.status} error={load.error} onRefresh={load.reload}
      empty="Chưa có phiên luyện tập nào được hoàn thành."
      filters={[{ id: 'advisor_id', label: 'Tất cả tư vấn viên', options: options(advisorNames) },
        { id: 'scenario_id', label: 'Tất cả kịch bản', options: options(scenarioNames) },
        { id: 'status', label: 'Tất cả trạng thái', options: statuses }]}
      remote={{ controls, total: load.data?.total_items || 0,
        fetchPage: async page => (await managerApi.getAttemptPage(page)).items }} />
  </section>;
}

export function ManagerReviewView({ currentUser, onLogout, notificationButton, target }) {
  const [nav, setNav] = useState({ page: "dashboard", target });
  const activeTab = nav.target === target ? nav.page : target?.page || nav.page;
  const setActiveTab = (page) => setNav({ page, target });
  const [selected, setSelected] = useState(null);
  const [actionError, setActionError] = useState("");
  const [refreshToken, setRefreshToken] = useState(0);

  const queueLoad = useLoad(() => managerApi.getReviewQueue(), "queue", "Không thể tải hàng đợi duyệt.");
  const advisorsLoad = useLoad(() => managerApi.getAdvisors().catch(() => []), "advisors");
  const scenariosLoad = useLoad(() => scenarioApi.getScenarios().catch(() => []), "scenarios");

  useLiveEvent(({ event_type, payload }) => {
    const ready = event_type === 'live.ready';
    if (ready || (event_type === 'manager.changed' && payload.state === 'practice')) {
      queueLoad.reload();
      setRefreshToken((previous) => previous + 1);
    }
    if (ready || (event_type === 'manager.changed' && payload.state === 'account')) {
      advisorsLoad.reload();
    }
    if (ready) scenariosLoad.reload();
  });

  const queue = useMemo(() => [...(queueLoad.data || [])].sort(byOldest), [queueLoad.data]);
  const advisorNames = useMemo(
    () => Object.fromEntries((advisorsLoad.data || []).map((item) => [item.advisor_id, item.display_name])),
    [advisorsLoad.data],
  );
  const scenarioNames = useMemo(
    () => Object.fromEntries((scenariosLoad.data || []).map((item) => [item.scenario_id, item.title])),
    [scenariosLoad.data],
  );

  const openReview = async (sessionId) => {
    setActionError("");
    try {
      setSelected(await managerApi.getReviewDetail(sessionId));
    } catch (cause) {
      setActionError(cause.message || "Không thể tải chi tiết phiên luyện tập.");
    }
  };

  const currentId = selected?.attempt.session_id;
  const queueIndex = queue.findIndex((item) => item.session_id === currentId);
  const others = queue.filter((item) => item.session_id !== currentId);
  // The next pending review: the one after this in the oldest-first queue, else the first other one.
  const nextId = (queueIndex >= 0 ? queue[queueIndex + 1]?.session_id : undefined) ?? others[0]?.session_id;

  const approve = async (decision) => {
    try {
      await managerApi.approveReview(currentId, decision);
    } catch (error) {
      const latest = await managerApi.getReviewDetail(currentId).catch(() => null);
      if (!latest?.manager_review) throw error;
      setSelected(latest);
      queueLoad.reload();
      setRefreshToken((value) => value + 1);
      return;
    }
    queueLoad.reload();
    setRefreshToken((value) => value + 1);
    setSelected(null);
    if (nextId) await openReview(nextId);
  };

  const skip = () => {
    if (nextId) openReview(nextId);
  };

  return (
    <TableAccount.Provider value={currentUser?.user_id}>
    <ManagerLayout
        activeTab={activeTab}
        onTabChange={setActiveTab}
        currentUser={currentUser}
        pendingCount={queue.length}
        notificationButton={notificationButton}
        onLogout={onLogout}
    >
        {actionError && (
          <p className="md-state md-state--error" role="alert">
            {actionError} <button type="button" className="md-link-btn" onClick={() => setActionError("")}>Đóng</button>
          </p>
        )}
        {activeTab === "assignments" && <ManagerAssignmentsView onNavigateTab={setActiveTab} />}
        {activeTab === "accounts" && <ManagerAccountsView />}
        {activeTab === "showrooms" && <ManagerShowroomsView />}
        {activeTab === "scenarios" && <ManagerScenariosView onScenariosChanged={scenariosLoad.reload} />}
        {activeTab === "audit" && <ManagerAuditView />}
        {activeTab === "knowledge" && <ManagerKnowledgeView />}
        {activeTab === "dashboard" && (
          <ManagerDashboard
            queue={queue}
            queueStatus={queueLoad.status}
            queueError={queueLoad.error}
            onRetryQueue={queueLoad.reload}
            advisorNames={advisorNames}
            scenarioNames={scenarioNames}
            onOpenReview={openReview}
            onNavigateTab={setActiveTab}
            refreshToken={refreshToken}
          />
        )}
        {activeTab === "reports" && (
          <>
            <ManagerPageHeading icon={History} title="Lịch sử luyện tập"
              description="Xem lại bài luyện và duyệt kết quả của đội ngũ." />
            <HistoryTable advisorNames={advisorNames} scenarioNames={scenarioNames} onOpenReview={openReview} refreshToken={refreshToken} />
          </>
        )}

      {selected && (
        <ManagerReviewModal
          detail={selected}
          advisorName={advisorNames[selected.attempt.advisor_id] || selected.attempt.advisor_id}
          scenarioTitle={scenarioNames[selected.attempt.scenario_id] || selected.attempt.scenario_id}
          position={queueIndex >= 0 ? { index: queueIndex + 1, total: queue.length } : null}
          hasNext={Boolean(nextId)}
          onClose={() => setSelected(null)}
          onApprove={approve}
          onSkip={skip}
        />
      )}
    </ManagerLayout>
    </TableAccount.Provider>
  );
}
