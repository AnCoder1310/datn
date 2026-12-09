import { useEffect, useMemo, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { managerApi } from '../api/managerApi';
import { evidenceMessage } from '../../../shared/utils/trainingEvidence';
import { useDialogFocus } from '../../../shared/hooks/useDialogFocus';
import { CRITERION_LABEL, fmtDayMonth, fmtScore } from '../../../shared/utils/scoreFormat';
import './reviewPanel.css';

const FINDING_STATUS = {
  supported: 'Đúng với nguồn',
  contradicted: 'Sai so với nguồn',
  unverifiable: 'Chưa kiểm chứng được',
};
const FINDING_SEVERITY = { warning: 'Mức cảnh báo', critical: 'Mức nghiêm trọng' };

function VoiceUsageCard({ sessionId }) {
  const [usage, setUsage] = useState(null);
  const [status, setStatus] = useState('loading');
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    managerApi.getVoiceUsage(sessionId)
      .then((result) => {
        if (!active) return;
        setUsage(result);
        setStatus('ready');
      })
      .catch((loadError) => {
        if (!active) return;
        setError(loadError.message || 'Không thể tải chi phí giọng nói.');
        setStatus('error');
      });
    return () => { active = false; };
  }, [sessionId]);

  const retry = async () => {
    setStatus('loading');
    setError('');
    try {
      setUsage(await managerApi.getVoiceUsage(sessionId));
      setStatus('ready');
    } catch (loadError) {
      setError(loadError.message || 'Không thể tải chi phí giọng nói.');
      setStatus('error');
    }
  };

  return (
    <article className="rp-card rp-voice">
      <h4>Sử dụng giọng nói của phiên này</h4>
      {status === 'loading' && <p role="status">Đang tải số liệu giọng nói…</p>}
      {status === 'error' && <p role="alert">{error} <button type="button" className="rp-link" onClick={retry}>Thử lại</button></p>}
      {status === 'ready' && usage && (
        usage.stt_requests + usage.tts_requests === 0
          ? <p>Phiên này chưa sử dụng giọng nói.</p>
          : <>
            <p>Nhận dạng: {usage.stt_requests} lượt, {usage.stt_billed_seconds.toFixed(1)} giây tính phí</p>
            <p>Phát giọng khách: {usage.tts_requests} lượt, {usage.tts_characters} ký tự</p>
            <p><strong>Chi phí ước tính: ${usage.estimated_usd.toFixed(6)}</strong></p>
            <small>Ước tính theo đơn giá cấu hình; hóa đơn nhà cung cấp có thể khác.</small>
          </>
      )}
    </article>
  );
}


function DealDiagnosticCard({ sessionId }) {
  const [diagnostic, setDiagnostic] = useState(null);
  const [status, setStatus] = useState('loading');

  useEffect(() => {
    let active = true;
    managerApi.getDealDiagnostic(sessionId)
      .then((res) => {
        if (!active) return;
        setDiagnostic(res);
        setStatus('ready');
      })
      .catch(() => {
        if (!active) return;
        setStatus('error');
      });
    return () => { active = false; };
  }, [sessionId]);

  if (status === 'loading') {
    return <article className="rp-card rp-voice"><p style={{ color: 'var(--color-text-secondary)' }}>Đang tải phân tích chẩn đoán deal...</p></article>;
  }
  if (status === 'error' || !diagnostic) return null;

  const statusColors = {
    WON: { color: 'var(--color-text-primary)', bg: 'var(--color-white)', label: 'Deal thành công' },
    RISK: { color: 'var(--color-text-primary)', bg: 'var(--color-border)', label: 'Deal có rủi ro' },
    LOST: { color: 'var(--color-text-primary)', bg: 'var(--color-border)', label: 'Rớt deal / Điểm yếu' },
  }[diagnostic.deal_status] || { color: 'var(--color-text-primary)', bg: 'var(--color-white)', label: diagnostic.deal_status };

  return (
    <article className="rp-card rp-voice" style={{ borderLeft: `4px solid ${statusColors.color}`, marginTop: '12px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
        <h4 style={{ margin: 0 }}>Chẩn đoán Deal & Điểm gãy hội thoại (RCA)</h4>
        <span style={{ padding: '2px 8px', borderRadius: '12px', fontSize: '11px', fontWeight: 600, color: statusColors.color, background: statusColors.bg }}>
          {statusColors.label}
        </span>
      </div>
      <p style={{ margin: '4px 0', fontSize: '13px' }}>
        <strong>Lỗi chính:</strong> {diagnostic.root_cause_title} ({diagnostic.root_cause_category})
      </p>
      {diagnostic.critical_turn && (
        <p style={{ margin: '4px 0', fontSize: '12px', color: 'var(--color-text-secondary)' }}>
          <strong>Lượt bước ngoặt:</strong> Lượt {diagnostic.critical_turn}
        </p>
      )}
      <p style={{ margin: '4px 0', fontSize: '13px', color: 'var(--color-text-secondary)' }}>
        <strong>Phân tích:</strong> {diagnostic.root_cause_explanation}
      </p>
      <div style={{ marginTop: '8px', padding: '12px', background: 'var(--color-white)', border: '1px solid var(--color-border)', borderRadius: '8px', fontSize: '12px' }}>
        <strong style={{ color: 'var(--color-text-primary)' }}>Khuyến nghị cho tư vấn viên:</strong>
        <p style={{ margin: '4px 0 0 0', color: 'var(--color-text-primary)' }}>{diagnostic.remediation_advice}</p>
        <p style={{ margin: '6px 0 0 0', fontStyle: 'italic', color: 'var(--color-text-secondary)' }}>
          "{diagnostic.recommended_script}"
        </p>
      </div>
    </article>
  );
}

function mean(values) {
  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
}

function ReviewContent({ detail, advisorName, scenarioTitle, position, hasNext, onClose, onApprove, onSkip }) {
  const draft = detail.ai_evaluation.result;
  const approvedReview = detail.manager_review;
  const canReview = Boolean(draft && !approvedReview && detail.attempt.evaluation_status === 'complete');
  const shown = approvedReview?.approved_result || draft;
  const messages = useMemo(() => detail.session.messages || [], [detail.session.messages]);
  const turnOf = useMemo(
    () => Object.fromEntries(messages.map((message, index) => [message.message_id, index + 1])),
    [messages],
  );
  const aiByCriterion = useMemo(
    () => Object.fromEntries((draft?.evaluations || []).map((item) => [item.criterion, item])),
    [draft],
  );
  const [scores, setScores] = useState(() => Object.fromEntries(
    (draft?.evaluations || []).filter((item) => item.status === 'assessed').map((item) => [item.criterion, item.score]),
  ));
  const [reasons, setReasons] = useState({});
  const [comment, setComment] = useState('');
  const [status, setStatus] = useState('idle');
  const [error, setError] = useState('');
  const [panel, setPanel] = useState('scores');
  const [selected, setSelected] = useState(null);
  const selectionRef = useRef(null);
  const saving = useRef(false);
  useEffect(() => {
    if (!selected || panel !== 'transcript') return;
    selectionRef.current?.focus({ preventScroll: true });
    selectionRef.current?.scrollIntoView?.({ block: 'nearest' });
  }, [selected, panel]);

  const isChanged = (criterion) => canReview && aiByCriterion[criterion]?.status === 'assessed' && scores[criterion] !== aiByCriterion[criterion].score;
  const changedKeys = Object.keys(scores).filter(isChanged);

  const aiOverall = draft?.overall_score ?? null;
  let finalOverall;
  let changedCount;
  if (canReview) {
    finalOverall = mean(Object.values(scores));
    changedCount = changedKeys.length;
  } else {
    finalOverall = shown?.overall_score ?? null;
    changedCount = (shown?.evaluations || []).filter((item) => item.status === 'assessed' && aiByCriterion[item.criterion]?.score !== item.score).length;
  }

  const jumpToMessage = (evidence, criterion) => {
    setSelected({ ...evidence, criterion });
    setPanel('transcript');
  };

  const submit = async (event) => {
    event.preventDefault();
    if (!canReview || saving.current) return;
    const missing = changedKeys.filter((key) => !(reasons[key] || '').trim());
    if (missing.length) {
      setError(`Nhập lý do sửa điểm cho: ${missing.map((key) => CRITERION_LABEL[key] || key).join(', ')}.`);
      document.getElementById(`rp-reason-${missing[0]}`)?.focus();
      return;
    }
    const overrides = Object.fromEntries(changedKeys.map((key) => [key, { score: scores[key], reason: reasons[key].trim() }]));
    const decision = { score_overrides: overrides };
    if (comment.trim()) decision.general_comment = comment.trim();
    saving.current = true;
    setStatus('saving');
    setError('');
    try {
      await onApprove(decision);
    } catch (approvalError) {
      saving.current = false;
      setStatus('idle');
      setError(approvalError.message || 'Không thể lưu đánh giá. Vui lòng thử lại.');
    }
  };

  const completed = fmtDayMonth(detail.attempt.completed_at);
  const aiLabel = aiOverall == null ? 'không có' : fmtScore(aiOverall);

  return (
    <>
      <header className="rp-head">
        <div className="rp-head-main">
          {canReview && position && <p className="rp-eyebrow">Bài {position.index} trong {position.total} chờ duyệt</p>}
          {approvedReview && <p className="rp-eyebrow">Đã duyệt{fmtDayMonth(approvedReview.reviewed_at) && ` ngày ${fmtDayMonth(approvedReview.reviewed_at)}`}</p>}
          <h2 id="rp-title">{advisorName}</h2>
          <p className="rp-scenario">{scenarioTitle}</p>
          <p className="rp-eyebrow">{completed && `Hoàn thành ${completed}, `}{messages.length} tin nhắn.</p>
        </div>
        <div
          className="rp-total"
          role="status"
          aria-label={`Điểm tổng sau duyệt ${fmtScore(finalOverall)} trên 3, AI chấm ${aiLabel}, đã đổi ${changedCount} điểm`}
        >
          <div className="rp-total-label">{canReview ? 'Điểm dự kiến sau duyệt' : approvedReview ? 'Điểm đã duyệt' : 'Điểm AI'}</div>
          <div className="rp-total-value">
            {changedCount > 0 && aiOverall != null && <s>{fmtScore(aiOverall)}</s>}
            <strong>{fmtScore(finalOverall)}</strong>
            <span>/ 3</span>
          </div>
          <div className={changedCount > 0 ? 'rp-total-delta rp-total-delta--changed' : 'rp-total-delta'}>
            {changedCount > 0 ? `Đã đổi ${changedCount} điểm so với AI` : 'Chưa đổi điểm nào so với AI'}
          </div>
        </div>
        <button type="button" className="rp-close" aria-label="Đóng" onClick={onClose}><X size={18} aria-hidden="true" /></button>
      </header>

      <div className="rp-panel-tabs" role="group" aria-label="Nội dung bài luyện tập">
        <button type="button" aria-pressed={panel === 'transcript'} onClick={() => setPanel('transcript')}>Hội thoại</button>
        <button type="button" aria-pressed={panel === 'scores'} onClick={() => setPanel('scores')}>Đánh giá</button>
      </div>
      <form key={approvedReview ? 'approved' : 'draft'} className={`rp-body rp-panel-${panel}`} onSubmit={submit} noValidate>
        <section className="rp-transcript" aria-labelledby="rp-transcript-h">
          <h3 id="rp-transcript-h">Hội thoại{selected?.criterion && <> · {selected.criterion}</>}</h3>
          {messages.length === 0 ? <p className="rp-empty">Phiên này chưa có hội thoại.</p> : (
            <ol>
              {messages.map((message, index) => {
                const quote = selected?.message_id === message.message_id ? selected.quote : null;
                const match = quote ? message.content.indexOf(quote) : -1;
                return <li key={message.message_id} className={`rp-msg rp-msg--${message.role === 'advisor' ? 'advisor' : 'customer'}`}>
                  <span className="rp-msg-who">{message.role === 'advisor' ? 'Tư vấn viên' : 'Khách hàng'}, tin {index + 1}
                    {message.timestamp && <> · <time dateTime={message.timestamp}>{new Date(message.timestamp).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}</time></>}
                  </span>
                  <div ref={match >= 0 ? selectionRef : null} tabIndex={match >= 0 ? -1 : undefined} className="rp-bubble">
                    {match >= 0 ? <>{message.content.slice(0, match)}<mark>{quote}</mark>{message.content.slice(match + quote.length)}</> : message.content}
                  </div>
                </li>;
              })}
            </ol>
          )}
        </section>

        <section className="rp-scores" aria-label="Điểm và bằng chứng">
          <div className="rp-scroll">
            <h3>Điểm và bằng chứng</h3>
            {!shown && <p className="rp-error" role="alert">Bài này chưa có bản chấm AI hợp lệ để quản lý duyệt.</p>}
            {shown && <article className="rp-card">
              <h4>Tóm tắt đánh giá · Rubric {shown.rubric_version}</h4>
              {shown.summary_strengths?.length > 0 && <><strong>Điểm mạnh</strong><ul>{shown.summary_strengths.map((item, i) => <li key={i}>{item}</li>)}</ul></>}
              {shown.summary_weaknesses?.length > 0 && <><strong>Điểm cần cải thiện</strong><ul>{shown.summary_weaknesses.map((item, i) => <li key={i}>{item}</li>)}</ul></>}
            </article>}
            {(shown?.evaluations || []).map((evaluation) => {
              const ai = aiByCriterion[evaluation.criterion];
              const assessed = evaluation.status === 'assessed';
              const changed = isChanged(evaluation.criterion);
              const finalScore = canReview ? scores[evaluation.criterion] : evaluation.score;
              const label = CRITERION_LABEL[evaluation.criterion] || evaluation.criterion;
              const reasonId = `rp-reason-${evaluation.criterion}`;
              return (
                <article key={evaluation.criterion} className={changed ? 'rp-card rp-card--changed' : 'rp-card'}>
                  <div className="rp-card-head">
                    <h4>{label}</h4>
                    {assessed ? (
                      <>
                        <span className="rp-muted">AI chấm</span>
                        <strong>{ai?.score ?? evaluation.score}</strong>
                        {canReview ? (
                          <label className="rp-select">
                            <span>Điểm duyệt</span>
                            <select
                              value={finalScore}
                              onChange={(event) => setScores((current) => ({ ...current, [evaluation.criterion]: Number(event.target.value) }))}
                              disabled={status === 'saving'}
                            >
                              {[1, 2, 3].map((score) => <option key={score} value={score}>{score}</option>)}
                            </select>
                          </label>
                        ) : (
                          <span className="rp-final">
                            <span className="rp-muted">Điểm duyệt</span> <strong>{finalScore}</strong>
                          </span>
                        )}
                      </>
                    ) : <span className="rp-muted">Chưa chấm</span>}
                  </div>
                  {evaluation.evidence.map((item) => {
                    const key = `${item.message_id}-${item.quote}`;
                    return evidenceMessage(messages, item)
                      ? <button type="button" key={key} className="rp-quote" onClick={() => jumpToMessage(item, label)}>
                          “{item.quote}” <span>Tin {turnOf[item.message_id]} trong hội thoại</span>
                        </button>
                      : <p className="rp-reason" key={key}>“{item.quote}” · Chưa đối chiếu được với hội thoại</p>;
                  })}
                  <p className="rp-reason">{evaluation.reason}</p>
                  {evaluation.improvement_suggestion && <p className="rp-reason"><strong>Gợi ý</strong> · {evaluation.improvement_suggestion}</p>}
                  {!canReview && evaluation.manager_reason && (
                    <p className="rp-manager-reason"><strong>Lý do sửa điểm {ai?.score} → {evaluation.score}:</strong> {evaluation.manager_reason}</p>
                  )}
                  {changed && (
                    <div className="rp-change">
                      <label htmlFor={reasonId}>
                        Lý do sửa điểm {aiByCriterion[evaluation.criterion].score} → {finalScore} <span>(bắt buộc)</span>
                      </label>
                      <textarea
                        id={reasonId}
                        rows="2"
                        maxLength={2000}
                        required
                        value={reasons[evaluation.criterion] || ''}
                        onChange={(event) => setReasons((current) => ({ ...current, [evaluation.criterion]: event.target.value }))}
                        disabled={status === 'saving'}
                      />
                    </div>
                  )}
                </article>
              );
            })}

            {shown && (
              <article className="rp-card">
                <h4>Kiểm tra thông tin</h4>
                {(shown.factual_findings || []).length === 0
                  ? <p className="rp-reason">Không có phát biểu nào cần đối chiếu.</p>
                  : (
                    <ul className="rp-findings">
                      {shown.factual_findings.map((finding) => (
                        <li key={`${finding.message_id}-${finding.claim}`}>
                          <p className="rp-reason">
                            {evidenceMessage(messages, { message_id: finding.message_id, quote: finding.claim })
                              ? <button type="button" className="rp-quote" onClick={() => jumpToMessage({ message_id: finding.message_id, quote: finding.claim }, 'Kiểm tra thông tin')}>
                                  Tin {turnOf[finding.message_id]} · “{finding.claim}”
                                </button>
                              : <>“{finding.claim}”</>}
                          </p>
                          <p className="rp-finding-meta">
                            {FINDING_STATUS[finding.status] || finding.status}
                            {FINDING_SEVERITY[finding.severity] ? `. ${FINDING_SEVERITY[finding.severity]}` : ''}. {finding.reason}
                          </p>
                        </li>
                      ))}
                    </ul>
                  )}
              </article>
            )}

            <VoiceUsageCard sessionId={detail.attempt.session_id} />
            <DealDiagnosticCard sessionId={detail.attempt.session_id} />
          </div>

          <footer className="rp-foot">
            {canReview ? (
              <>
                <label htmlFor="rp-general">Nhận xét chung <span>(không bắt buộc, tư vấn viên sẽ thấy)</span></label>
                <textarea
                  id="rp-general"
                  rows="2"
                  maxLength={2000}
                  value={comment}
                  onChange={(event) => setComment(event.target.value)}
                  disabled={status === 'saving'}
                />
              </>
            ) : approvedReview?.general_comment ? (
              <>
                <strong className="rp-foot-label">Nhận xét chung</strong>
                <p className="rp-general-text">{approvedReview.general_comment}</p>
              </>
            ) : null}
            {error && <p className="rp-error" role="alert">{error}</p>}
            <div className="rp-actions">
              {!canReview && <button type="button" className="rp-btn rp-btn--outline" onClick={onClose}>Đóng</button>}
              {canReview && onSkip && hasNext && (
                <button type="button" className="rp-btn rp-btn--outline" onClick={onSkip} disabled={status === 'saving'}>Bỏ qua, bài sau</button>
              )}
              {canReview && (
                <button type="submit" className="rp-btn rp-btn--primary" disabled={status === 'saving'}>
                  {status === 'saving' ? 'Đang lưu…' : (hasNext ? 'Duyệt và mở bài tiếp theo' : 'Duyệt bài này')}
                </button>
              )}
            </div>
          </footer>
        </section>
      </form>
    </>
  );
}

export function ManagerReviewModal({ detail, onClose, ...rest }) {
  const { ref, onKeyDown } = useDialogFocus(onClose);
  const sessionId = detail.attempt.session_id;
  useEffect(() => {
    ref.current?.focus();
  }, [ref, sessionId]);
  return (
    <div className="rp-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <aside
        ref={ref}
        tabIndex={-1}
        className="rp-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="rp-title"
        onKeyDown={onKeyDown}
      >
        <ReviewContent key={detail.attempt.session_id} detail={detail} onClose={onClose} {...rest} />
      </aside>
    </div>
  );
}
