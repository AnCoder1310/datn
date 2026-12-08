import { useState } from 'react';
import { managerApi } from '../../api/managerApi';
import { practiceApi } from '../../api/practiceApi';
import { useLoad } from '../../hooks/useLoad';
import { useLiveEvent } from '../../realtime/useLiveEvent';
import { DetailDialog } from '../copilot/customerWorkspace/WorkspacePrimitives';

const completed = plan => plan.completed_assignment_ids.length === plan.assignment_ids.length;

export function TrainingPlans({ assignments, advisors, refreshToken = 0 }) {
  const admin = Array.isArray(advisors);
  const plans = useLoad(admin ? managerApi.getTrainingPlans : practiceApi.getTrainingPlans, `training-plans-${refreshToken}`);
  const [editor, setEditor] = useState(null);
  const [advisorId, setAdvisorId] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const names = new Map((advisors || []).map(item => [item.advisor_id, item.display_name]));
  const titles = new Map(assignments.map(item => [item.assignment_id, item.title]));
  const eligible = [...names].filter(([id]) => assignments.some(item => item.advisor_id === id));

  useLiveEvent(({ event_type }) => {
    if (event_type === 'practice.changed') plans.reload();
  });

  function open(plan) {
    setEditor(plan);
    setAdvisorId('');
    setNotice('');
    setError('');
  }

  async function change(action, message) {
    setBusy(true);
    setError('');
    try {
      await action();
      setEditor(null);
      setNotice(message);
      plans.reload();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  function submit(event) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const trainingData = { title: fields.get('title').trim(), objective: fields.get('objective').trim() };
    if (!editor.plan_id) {
      const ids = fields.getAll('assignment_ids');
      if (!ids.length) {
        setError('Chọn ít nhất một bài đã giao.');
        return;
      }
      Object.assign(trainingData, { advisor_id: advisorId, assignment_ids: ids,
        source_session_id: fields.get('source_session_id').trim() || null });
    }
    void change(() => managerApi.saveTrainingPlan(editor.plan_id, trainingData), 'Đã lưu kế hoạch.');
  }

  const archive = editor?.plan_id && completed(editor);
  const items = plans.data || [];
  if (!admin && !items.length && !plans.error) return null;
  return <section className="manager-accounts-card">
    <h2>Kế hoạch luyện tập</h2>
    {admin && <button type="button" className="md-btn md-btn--outline" disabled={!eligible.length}
      onClick={() => open({})}>Tạo kế hoạch</button>}
    {notice && <p role="status">{notice}</p>}
    {plans.error && <p role="alert">{plans.error} <button type="button" onClick={plans.reload}>Thử lại</button></p>}
    {plans.status === 'ready' && !items.length && <p>Chưa có kế hoạch.</p>}
    {items.length > 0 && <ul>{items.map(plan => <li key={plan.plan_id}>
      <details>
        <summary>{plan.title} · {plan.completed_assignment_ids.length}/{plan.assignment_ids.length} bài hoàn thành
          {plan.archived_at && ' · Đã lưu trữ'}</summary>
        <p>{plan.objective}</p>
        {admin && <p>{names.get(plan.advisor_id) || plan.advisor_id}</p>}
        <ul>{plan.assignment_ids.map(id => <li key={id}>{titles.get(id) || id}
          {plan.completed_assignment_ids.includes(id) && ' · Hoàn thành'}</li>)}</ul>
        {admin && !plan.archived_at && <button type="button" onClick={() => open(plan)}>
          {completed(plan) ? 'Lưu trữ' : 'Sửa mục tiêu'}</button>}
      </details>
    </li>)}</ul>}
    {editor && <DetailDialog title={archive ? 'Lưu trữ kế hoạch' : editor.plan_id ? 'Sửa mục tiêu' : 'Tạo kế hoạch luyện tập'}
      onClose={() => { if (!busy) setEditor(null); }}>
      {archive ? <>
        <p>{editor.title}</p>
        {error && <p role="alert">{error}</p>}
        <button type="button" className="md-btn md-btn--primary" disabled={busy}
          onClick={() => { void change(() => managerApi.archiveTrainingPlan(editor.plan_id), 'Đã lưu trữ kế hoạch.'); }}>
          Xác nhận lưu trữ
        </button>
      </> : <form className="showroom-editor" onSubmit={submit}>
        <div className="showroom-fields">
          <label>Tên kế hoạch<input name="title" maxLength={200} defaultValue={editor.title} required /></label>
          <label>Mục tiêu<textarea name="objective" maxLength={2000} defaultValue={editor.objective} required /></label>
          {!editor.plan_id && <>
            <label>Tư vấn viên<select required value={advisorId} onChange={event => setAdvisorId(event.target.value)}>
              <option value="">Chọn tư vấn viên</option>
              {eligible.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select></label>
            <label>Mã phiên đánh giá hoàn thành, nếu có<input name="source_session_id" maxLength={120} /></label>
          </>}
        </div>
        {!editor.plan_id && advisorId && <fieldset key={advisorId} className="showroom-members">
          <legend>Bài đã giao</legend>
          {assignments.filter(item => item.advisor_id === advisorId).map(item => <label key={item.assignment_id}>
            <input name="assignment_ids" type="checkbox" value={item.assignment_id} />{item.title}
          </label>)}
        </fieldset>}
        {error && <p role="alert">{error}</p>}
        <button type="submit" className="md-btn md-btn--primary" disabled={busy}>Lưu</button>
      </form>}
    </DetailDialog>}
  </section>;
}
