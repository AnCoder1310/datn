import { ClipboardList, RefreshCw } from 'lucide-react';
import { ManagerPageHeading } from './ManagerPageHeading';
import { useLiveEvent } from '../../../shared/realtime/useLiveEvent';
import { useRef, useState } from 'react';
import { DataTable } from '../../../shared/components/common/DataTable';
import { useLoad } from '../../../shared/hooks/useLoad';
import { managerApi } from '../api/managerApi';
import { scenarioApi } from '../../../shared/api/scenarioApi';
import { AlertCircleIcon } from '../../../shared/components/common/Icons';
import { TrainingPlans } from '../../../shared/components/training/TrainingPlans';

const trainingPlanApi = { load: managerApi.getTrainingPlans, save: managerApi.saveTrainingPlan, archive: managerApi.archiveTrainingPlan };

const STATUS = { assigned: 'Đã giao', in_progress: 'Đang luyện', completed: 'Hoàn thành' };

function todayLocalDate() {
  const options = { year: 'numeric', month: '2-digit', day: '2-digit', timeZone: 'Asia/Ho_Chi_Minh' };
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en', options).formatToParts(new Date())
    .map(({ type, value }) => [type, value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}

export function ManagerAssignmentsView({ onNavigateTab }) {
  const load = useLoad(() => Promise.all([managerApi.getAssignments(), managerApi.getAdvisors(), scenarioApi.getScenarios()]),
    'admin-assignments', 'Không thể tải bài được giao.');
  const [assignments, advisors, scenarios] = load.data || [[], [], []];
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [success, setSuccess] = useState('');
  const pending = useRef(false);
  const [form, setForm] = useState({ title: '', advisor_id: '', scenario_id: '', due_date: '' });

  useLiveEvent(({ event_type, payload }) => {
    if (event_type === 'live.ready' || (event_type === 'manager.changed' && ['practice', 'assignment', 'account'].includes(payload.state))) {
      load.reload();
    }
  });

  const submit = async (event) => {
    event.preventDefault();
    if (pending.current) return;
    pending.current = true;
    setSaving(true);
    setSuccess('');
    setError('');
    try {
      await managerApi.createAssignment({
        title: form.title.trim(), advisor_id: form.advisor_id,
        scenario_id: form.scenario_id, due_date: form.due_date || null,
      });
      load.reload();
      setSuccess('Đã giao bài luyện tập.');
      setForm({ title: '', advisor_id: '', scenario_id: '', due_date: '' });
    } catch (cause) {
      setError(cause.message || 'Không thể giao bài. Vui lòng thử lại.');
    } finally {
      pending.current = false;
      setSaving(false);
    }
  };

  const advisorNames = Object.fromEntries(advisors.map((item) => [item.advisor_id, item.display_name]));
  const scenarioNames = Object.fromEntries(scenarios.map((item) => [item.scenario_id, item.title]));

  return (
    <section className="manager-assignment-page">
      <ManagerPageHeading icon={ClipboardList} title="Giao bài luyện tập"
        description="Giao kịch bản luyện tập và theo dõi tiến độ của tư vấn viên.">
        <button type="button" className="md-btn md-btn--outline" onClick={load.reload} disabled={load.status === 'loading'}>
          <RefreshCw size={15} aria-hidden="true" /> Làm mới
        </button>
      </ManagerPageHeading>

      {load.status === 'loading' && <p role="status">Đang tải bài luyện tập…</p>}
      {(error || load.error) && (
        <p role="alert" style={{ color: 'var(--color-text-primary)', marginBottom: 16 }}>
          {error || load.error} {load.status === 'error' && <button type="button" className="btn-outline" style={{ marginLeft: 8 }} onClick={load.reload}>Thử lại</button>}
        </p>
      )}

      {load.status === 'ready' && (
        <>
          {advisors.length === 0 && (
            <div className="manager-banner-warning">
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}><AlertCircleIcon style={{ width: 14, height: 14 }} /> Chưa có tài khoản Advisor hoạt động để giao bài.</span>
              {onNavigateTab && (
                <button
                  type="button"
                  className="manager-banner-warning-action"
                  onClick={() => onNavigateTab('accounts')}
                >
                  Chuyển sang tab "Tài khoản" để tạo ngay →
                </button>
              )}
            </div>
          )}

          <form onSubmit={submit} className="manager-assignment-form-card md-panel">
            <h2 className="md-panel-title">Giao bài mới</h2>
            <div className="manager-assignment-grid">
              <div className="form-group">
                <label className="form-label" htmlFor="assignment-title">Tiêu đề bài tập</label>
                <input id="assignment-title"
                  className="form-input"
                  required
                  maxLength={200}
                  disabled={saving}
                  value={form.title}
                  onChange={(event) => setForm({ ...form, title: event.target.value })}
                  placeholder="Ví dụ: Tư vấn VF 5 cho khách chạy dịch vụ"
                />
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="assignment-advisor">Tư vấn viên</label>
                <select id="assignment-advisor"
                  className="form-select"
                  required
                  value={form.advisor_id}
                  onChange={(event) => setForm({ ...form, advisor_id: event.target.value })}
                  disabled={saving || advisors.length === 0}
                >
                  <option value="">{advisors.length === 0 ? 'Chưa có Advisor' : 'Chọn tư vấn viên'}</option>
                  {advisors.map((item) => (
                    <option key={item.advisor_id} value={item.advisor_id}>
                      {item.display_name}
                    </option>
                  ))}
                </select>
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="assignment-scenario">Kịch bản</label>
                <select id="assignment-scenario"
                  className="form-select"
                  required
                  disabled={saving}
                  value={form.scenario_id}
                  onChange={(event) => setForm({ ...form, scenario_id: event.target.value })}
                >
                  <option value="">Chọn kịch bản</option>
                  {scenarios.map((item) => (
                    <option key={item.scenario_id} value={item.scenario_id}>
                      {item.title}
                    </option>
                  ))}
                </select>
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="assignment-due">Hạn hoàn thành</label>
                <input id="assignment-due"
                  type="date"
                  className="form-input"
                  min={todayLocalDate()}
                  disabled={saving}
                  value={form.due_date}
                  onChange={(event) => setForm({ ...form, due_date: event.target.value })}
                />
              </div>

            </div>
            <div className="manager-form-actions">
              <button
                type="submit"
                className="btn-primary manager-assignment-submit-btn"
                disabled={saving || advisors.length === 0 || scenarios.length === 0}
              >
                {saving ? 'Đang giao…' : 'Giao bài'}
              </button>
            </div>
          </form>

          {success && <p role="status" className="admin-success">{success}</p>}
          <section className="md-panel manager-directory" aria-labelledby="assignment-list-title">
            <h2 id="assignment-list-title" className="md-panel-title">Danh sách bài đã giao</h2>
            <DataTable id="assignments" title="Bài đã giao" rowKey={row => row.assignment_id} rows={assignments}
              searchLabel="Tìm tên bài, tư vấn viên hoặc kịch bản…" empty="Chưa có bài nào được giao."
              columns={[
                { id: 'title', label: 'Bài luyện', required: true, sortable: true, value: item => item.title },
                { id: 'advisor', label: 'Tư vấn viên', sortable: true, value: item => advisorNames[item.advisor_id] || item.advisor_id },
                { id: 'scenario', label: 'Kịch bản', value: item => scenarioNames[item.scenario_id] || item.scenario_id },
                { id: 'due', label: 'Hạn hoàn thành', sortable: true, value: item => item.due_date },
                { id: 'status', label: 'Trạng thái', value: item => STATUS[item.status] || item.status,
                  render: item => <span className={`ui-status-badge${STATUS[item.status] ? ` status-badge-${item.status}` : ''}`}>{STATUS[item.status] || item.status}</span> },
                { id: 'session', label: 'Mã phiên', hidden: true, value: item => item.session_id },
              ]}
              filters={[
                { id: 'status', label: 'Tất cả trạng thái', value: item => item.status,
                  options: Object.entries(STATUS).map(([value, label]) => ({ value, label })) },
                { id: 'advisor', label: 'Tất cả tư vấn viên', value: item => item.advisor_id,
                  options: Object.entries(advisorNames).map(([value, label]) => ({ value, label })) },
              ]} />
          </section>
          <TrainingPlans assignments={assignments} advisors={advisors} api={trainingPlanApi} />
        </>
      )}
    </section>
  );
}
