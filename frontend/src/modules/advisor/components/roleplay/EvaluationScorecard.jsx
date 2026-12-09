import { useRef, useState } from 'react';
import { BookIcon, CheckIcon, ChevronLeft, ClockIcon, LightbulbIcon, RefreshIcon, TargetIcon } from '../../../../shared/components/common/Icons';
import './roleplayScorecard.css';
import './advisorProgress.css';

import { TrainingTranscript } from './TrainingTranscript';
import { evidenceMessage } from '../../../../shared/utils/trainingEvidence';
import { CRITERION_LABEL as labels } from '../../../../shared/utils/scoreFormat';

function isAssessed(criterion) {
  return criterion.status === 'assessed' && [1, 2, 3].includes(criterion.score);
}

const scoreBands = { 3: 'Tốt', 2: 'Đạt', 1: 'Cần rèn' };
const checkLabels = {
  met: 'Đã thể hiện',
  missed: 'Cần cải thiện',
  unclear: 'Chưa đủ bằng chứng',
  not_applicable: 'Chưa có cơ hội',
};

function downloadReport(result, scenario, evaluation) {
  const lines = [
    'KẾT QUẢ ĐÁNH GIÁ LUYỆN TẬP',
    scenario?.title || 'Đánh giá phiên tư vấn khách hàng',
    `Phiên ID: ${result.session_id}`,
    `Rubric: ${evaluation.rubric_version || 'không rõ'}`,
    `Trạng thái: ${evaluation.review_status === 'manager_approved' ? 'Quản lý đã duyệt' : 'Bản nháp AI, chờ Quản lý duyệt'}`,
    `Tổng điểm: ${evaluation.overall_score ?? 'Chưa chấm'} / 3 · Đã chấm ${evaluation.assessed_criteria_count}/5 kỹ năng`,
    '', 'ĐIỂM MẠNH',
    ...(evaluation.summary_strengths?.length ? evaluation.summary_strengths : ['Chưa có dữ liệu nổi bật.']),
    '', 'ĐIỂM CẦN RÈN LUYỆN',
    ...(evaluation.summary_weaknesses?.length ? evaluation.summary_weaknesses : ['Chưa có nhận xét.']),
    '', 'CHI TIẾT RUBRIC',
  ];
  for (const criterion of evaluation.evaluations || []) {
    lines.push('', `${labels[criterion.criterion] || criterion.criterion}: ${criterion.score ?? 'Chưa chấm'} / 3`,
      criterion.score_basis || '',
      criterion.reason || '',
      ...(criterion.evidence || []).map((item) => `Trích dẫn: "${item.quote}"`),
      ...(criterion.checks || []).flatMap((check) => [
        `${check.label || checkLabels[check.verdict]} · ${check.reason}`,
        ...(check.evidence || []).map((item) => `"${item.quote}"`),
      ]),
      criterion.improvement_suggestion ? `Gợi ý: ${criterion.improvement_suggestion}` : '',
      criterion.practice_example ? `Câu nói có thể thử · "${criterion.practice_example}"` : '');
  }
  const url = URL.createObjectURL(new Blob([lines.join('\n')], { type: 'text/plain;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = `danh-gia-${result.session_id || 'practice'}.txt`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

export function EvaluationScorecard({ result, scenario, onRetry, onBackToCatalog, messages = [], generalComment = null, history = null, focus, onTargetedRetry, targetedStarting, targetError, comparison, onOpenSource, initialSelection }) {
  const [collapsed, setCollapsed] = useState({});
  const verifiedSelection = evidenceMessage(messages, initialSelection) ? initialSelection : null;
  const [panel, setPanel] = useState(verifiedSelection ? 'transcript' : 'feedback');
  const [selection, setSelection] = useState(verifiedSelection);
  const transcriptRef = useRef(null);
  const showEvidence = (evidence, criterion) => {
    setPanel('transcript');
    setSelection({ ...evidence, criterion });
  };
  if (!result?.result) {
    return (
      <div className="evaluation-pending" role="status">
        <ClockIcon aria-hidden="true" />
        <h2>Đang tổng hợp đánh giá từ Hệ thống Chấm điểm AI...</h2>
        <p>Hệ thống đang đối chiếu hội thoại với 5 tiêu chí Rubric chuẩn và kiểm chứng thông số sản phẩm.</p>
        <button type="button" onClick={onBackToCatalog}>Về danh sách tình huống</button>
      </div>
    );
  }

  const evaluation = result.result;
  const approved = evaluation.review_status === 'manager_approved';
  const score = typeof evaluation.overall_score === 'number' ? evaluation.overall_score : null;
  const scoreText = score === null ? '—' : score.toLocaleString('vi-VN', { maximumFractionDigits: 1 });
  const progress = score === null ? 0 : Math.min(100, Math.max(0, score / 3 * 100));


  return (
    <div className="evaluation-page">
      <header className="evaluation-header">
        <div className="evaluation-toolbar">
          <button type="button" className="evaluation-back" onClick={onBackToCatalog}><ChevronLeft aria-hidden="true" /> Quay lại danh sách</button>
          <button type="button" className="evaluation-download" onClick={() => {
            setPanel('transcript');
            requestAnimationFrame(() => {
              transcriptRef.current?.focus({ preventScroll: true });
              transcriptRef.current?.scrollIntoView({ block: 'nearest' });
            });
          }}>Xem hội thoại</button>
          <button type="button" className="evaluation-download" onClick={() => downloadReport(result, scenario, evaluation)}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 3v12m-4-4 4 4 4-4M4 16v4h16v-4" /></svg>
            Tải báo cáo
          </button>
        </div>
        <span className="evaluation-eyebrow">KẾT QUẢ ĐÁNH GIÁ LUYỆN TẬP • RUBRIC {evaluation.rubric_version || 'chưa rõ'}</span>
        <h1>{scenario?.title || 'Đánh giá phiên tư vấn khách hàng'}</h1>
        <p>Phiên ID: {result.session_id} <span aria-hidden="true">•</span> Trạng thái: <strong>{approved ? 'Quản lý đã duyệt' : 'Bản nháp AI (Chờ Quản lý duyệt)'}</strong> <span aria-hidden="true">•</span> Đã chấm {evaluation.assessed_criteria_count}/5 kỹ năng</p>
      </header>

      {comparison && <section className="evaluation-extra">
        <h2>Tiến bộ kỹ năng · {labels[comparison.previous.criterion.criterion]}</h2>
        {comparison.status === 'ready' ? <>
          <p><strong>{comparison.previous.criterion.score} / 3 → {comparison.current.score} / 3</strong>
            {' · '}{comparison.difference > 0 ? `Tăng ${comparison.difference} điểm` : comparison.difference < 0 ? `Giảm ${-comparison.difference} điểm` : 'Điểm giữ nguyên'}</p>
          <p>Mốc trước · {comparison.previous.review_status === 'manager_approved' ? 'Đã duyệt khi bắt đầu luyện lại' : 'Điểm AI khi bắt đầu luyện lại'}</p>
          <p>{comparison.previous.criterion.reason}</p>
          {comparison.previous.criterion.evidence.map((item) => <button type="button" key={item.message_id + item.quote}
            onClick={() => onOpenSource(comparison.previous.source_session_id, { ...item, criterion: labels[comparison.previous.criterion.criterion] })}>
            “{item.quote}”
          </button>)}
          <p>Lần này · {comparison.current_review_status === 'manager_approved' ? 'Đã duyệt' : 'Điểm AI đang chờ duyệt'}</p>
          <p>{comparison.current.reason}</p>
          {comparison.current.evidence.map((item) => <button type="button" key={item.message_id + item.quote} onClick={() => showEvidence(item, labels[comparison.current.criterion])}>“{item.quote}”</button>)}
          {comparison.current.improvement_suggestion && <p>{comparison.current.improvement_suggestion}</p>}
        </> : <p>{comparison.status === 'rubric_changed' ? 'Hai lần dùng phiên bản rubric khác nhau.' : 'Chưa đủ bằng chứng hoặc điểm để so sánh.'}</p>}
        <button type="button" onClick={() => onOpenSource(comparison.previous.source_session_id)}>Mở phiên gốc</button>
      </section>}

      {focus ? <section className="evaluation-highlight" aria-labelledby="evaluation-highlight-heading">
        <h2 id="evaluation-highlight-heading">Kỹ năng ưu tiên · {labels[focus.criterion.criterion]}</h2>
        <p><strong>{focus.criterion.score} / 3 · {scoreBands[focus.criterion.score]}</strong> {focus.criterion.reason}</p>
        {focus.critical_error && <p>Ưu tiên vì phát hiện lỗi nghiêm trọng đã được đối chiếu với tài liệu.</p>}
        {focus.tied && <p>Khi bằng điểm và cùng mức ưu tiên, hệ thống chọn theo thứ tự rubric.</p>}
        <p>Mục tiêu lần tới · {focus.criterion.improvement_suggestion}</p>
        {focus.criterion.evidence.filter((item) => evidenceMessage(messages, item)).map((item) => (
          <button key={item.message_id + item.quote} type="button" onClick={() => showEvidence(item, labels[focus.criterion.criterion])}>“{item.quote}”</button>
        ))}
        <button type="button" disabled={targetedStarting} onClick={() => onTargetedRetry(focus)}>{targetedStarting ? 'Đang chuẩn bị…' : 'Luyện lại kỹ năng này'}</button>
        {targetError && <p role="alert">{targetError}</p>}
      </section> : <p className="evaluation-extra">Chưa có kỹ năng cần luyện lại với đủ bằng chứng.</p>}

      <section className="evaluation-overview" aria-label="Tổng quan đánh giá">
        <div className="evaluation-score-side">
          <div className="evaluation-score-ring" style={{ '--score-progress': `${progress}%` }} aria-label={`Tổng điểm ${scoreText} trên 3`}>
            <div><strong>{scoreText}</strong><span>/ 3</span><small>Tổng điểm</small></div>
          </div>
          <span className={`evaluation-status ${approved ? 'approved' : ''}`}>{approved ? <CheckIcon aria-hidden="true" /> : <ClockIcon aria-hidden="true" />}{approved ? 'KẾT QUẢ ĐÃ DUYỆT' : 'Chờ quản lý duyệt. Điểm chỉ tính vào tiến độ sau khi duyệt.'}</span>
        </div>
        <div className="evaluation-overview-body">
          <h2>Tổng quan đánh giá</h2>
          <p><strong>{evaluation.passed === true ? 'Đạt yêu cầu' : evaluation.passed === false ? 'Chưa đạt yêu cầu' : 'Chưa có kết luận đạt'}</strong></p>

          {evaluation.closing_outcome_label && <p className="evaluation-closing-outcome">Kết quả chốt: <strong>{evaluation.closing_outcome_label}</strong></p>}
          <div className="evaluation-summary-grid">
            <div className="evaluation-summary-card strengths">
              <h3><span><CheckIcon aria-hidden="true" /></span>Điểm mạnh nổi bật</h3>
              {evaluation.summary_strengths?.length
                ? <ul>{evaluation.summary_strengths.map((item, index) => <li key={index}>{item}</li>)}</ul>
                : <p>Chưa có dữ liệu nổi bật.</p>}
            </div>
            <div className="evaluation-summary-card weaknesses">
              <h3><span aria-hidden="true">▥</span>Điểm cần rèn luyện</h3>
              {evaluation.summary_weaknesses?.length
                ? <ul>{evaluation.summary_weaknesses.map((item, index) => <li key={index}>{item}</li>)}</ul>
                : <p>Chưa có nhận xét.</p>}
            </div>
          </div>
        </div>
      </section>

      <div className="training-panel-tabs" role="group" aria-label="Nội dung đánh giá">
        <button type="button" aria-pressed={panel === 'feedback'} onClick={() => setPanel('feedback')}>Nhận xét</button>
        <button type="button" aria-pressed={panel === 'transcript'} onClick={() => setPanel('transcript')}>Hội thoại</button>
      </div>
      <div className={`training-result-columns training-panel-${panel}`}>
      <div className="training-feedback">
      <div className="evaluation-section-heading"><h2>Chi tiết 5 Tiêu chí Rubric Đánh giá</h2><span><ClockIcon aria-hidden="true" /> Đã chấm {evaluation.assessed_criteria_count}/5 kỹ năng</span></div>
      <div className="evaluation-criteria">
        {(evaluation.evaluations || []).map((criterion, index) => {
          const isOpen = collapsed[index] !== true;
          const panelId = `evaluation-criterion-${index}`;
          return (
            <section id={`evaluation-criterion-row-${index}`} className="evaluation-criterion" key={criterion.criterion || index}>
              <button type="button" className="evaluation-criterion-toggle" aria-expanded={isOpen} aria-controls={panelId} onClick={() => setCollapsed((current) => ({ ...current, [index]: !current[index] }))}>
                <span className="evaluation-criterion-number">{index + 1}</span>
                <span className="evaluation-criterion-name">{labels[criterion.criterion] || criterion.criterion}</span>
                <span className={`evaluation-criterion-score ${isAssessed(criterion) ? `band-${criterion.score}` : 'unassessed'}`}>{isAssessed(criterion) ? <><strong>{criterion.score} / 3</strong> {scoreBands[criterion.score]}</> : 'Chưa đủ dữ liệu'}</span>
                <span className={`evaluation-chevron ${isOpen ? 'open' : ''}`} aria-hidden="true">⌄</span>
              </button>
              {isOpen && <div id={panelId} className="evaluation-criterion-detail">
                <div className="evaluation-reason"><TargetIcon aria-hidden="true" /><div><h3>Nhận xét</h3><p>{criterion.reason || (criterion.status === 'assessed' ? 'Chưa có nhận xét.' : 'Chưa chấm tiêu chí này từ hội thoại.')}</p></div></div>
                {criterion.score_basis && <div className="evaluation-score-basis"><h3>Căn cứ tính điểm</h3><p>{criterion.score_basis}</p></div>}
                {criterion.evidence?.length > 0 && <div className="evaluation-evidence">
                  <h3><span aria-hidden="true">“</span> Trích dẫn bằng chứng từ hội thoại</h3>
                  {criterion.evidence.map((item, evidenceIndex) => <div className="evaluation-quote" key={evidenceIndex}>
                    {evidenceMessage(messages, item)
                      ? <button type="button" onClick={() => showEvidence(item, labels[criterion.criterion] || criterion.criterion)}>"{item.quote}" <span aria-hidden="true">↗</span></button>
                      : <span>"{item.quote}" <small>· Chưa đối chiếu được với hội thoại</small></span>}
                  </div>)}
                </div>}
                {criterion.checks?.length > 0 && <div className="evaluation-checks">
                  <h3>Hành vi được đánh giá</h3>
                  <ul className="evaluation-observations">
                    {criterion.checks.map((check) => (
                      <li key={check.check_id}>
                        <div className="evaluation-check-heading">
                          {check.label && <strong>{check.label}</strong>}
                          <span className={`evaluation-check-status status-${check.verdict}`}>{checkLabels[check.verdict]}</span>
                        </div>
                        <p>{check.reason}</p>
                        {check.evidence?.map((item, evidenceIndex) => <div className="evaluation-quote" key={evidenceIndex}>
                          {evidenceMessage(messages, item)
                            ? <button type="button" onClick={() => showEvidence(item, check.label || labels[criterion.criterion])}>“{item.quote}” <span aria-hidden="true">↗</span></button>
                            : <span>“{item.quote}”</span>}
                        </div>)}
                      </li>
                    ))}
                  </ul>
                </div>}
                {criterion.manager_reason && <p className="ap-manager-reason"><strong>Lý do quản lý sửa điểm:</strong> {criterion.manager_reason}</p>}
                {criterion.improvement_suggestion && <div className="evaluation-improvement"><LightbulbIcon aria-hidden="true" /><div><h3>Gợi ý cải thiện</h3><p>{criterion.improvement_suggestion}</p></div></div>}
                {criterion.practice_example && <div className="evaluation-practice-example"><h3>Câu nói có thể thử</h3><p>“{criterion.practice_example}”</p></div>}
              </div>}
            </section>
          );
        })}
      </div>

      {evaluation.factual_findings?.length > 0 && <section className="evaluation-extra">
        <h2><BookIcon aria-hidden="true" /> Đối chiếu thông tin với Kho Kiến thức VinFast</h2>
        {evaluation.factual_findings.map((finding, index) => {
          const evidence = { message_id: finding.message_id, quote: finding.claim };
          const findingStatus = { supported: 'Đúng với nguồn', contradicted: 'Sai so với nguồn', unverifiable: 'Chưa kiểm chứng' };
          return <div className="evaluation-finding" key={index}>
            <div>{evidenceMessage(messages, evidence)
              ? <button type="button" onClick={() => showEvidence(evidence, 'Kiểm tra thông tin')}>“{finding.claim}”</button>
              : <strong>“{finding.claim}”</strong>}
              <p>{finding.reason}</p>
              {finding.source_references?.length > 0 && <ul className="evaluation-sources">
                {finding.source_references.map((source) => (
                  <li key={source.source_id}>
                    <small>{source.source_id} · phiên bản {source.version}</small>
                    <blockquote>“{source.quote}”</blockquote>
                  </li>
                ))}
              </ul>}
            </div>
            <span>{findingStatus[finding.status] || finding.status}</span>
          </div>;
        })}
      </section>}
      {evaluation.recommended_next_practice && <section className="evaluation-extra"><h2>Gợi ý luyện tập tiếp</h2><p>{evaluation.recommended_next_practice.reason}</p></section>}
      {generalComment && <div className="ap-manager-note"><h3>Nhận xét chung của quản lý</h3><p>{generalComment}</p></div>}
      <div className="evaluation-actions">
        <button type="button" onClick={onBackToCatalog}>Về danh sách kịch bản</button>
        <button type="button" onClick={onRetry} disabled={!onRetry}><RefreshIcon aria-hidden="true" /> Luyện tập lại kịch bản này</button>
      </div>
      </div>
      <TrainingTranscript messages={messages} selection={selection} transcriptRef={transcriptRef} />
      </div>
      {history}
    </div>
  );
}
