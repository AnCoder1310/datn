import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from 'react';
import { Lightbulb } from 'lucide-react';
import { ModeChooserDialog } from './ModeChooserDialog';
import { ScenarioCatalog } from './ScenarioCatalog';
import { PracticeRoom } from './PracticeRoom';
import { TrainingTranscript } from './TrainingTranscript';
import { EvaluationScorecard } from './EvaluationScorecard';
import { HistoryModal } from './HistoryModal';
import { AdvisorAssignmentsView } from './AdvisorAssignmentsView';
import { TrainingPlans } from '../../../../shared/components/training/TrainingPlans';
import { AdvisorProgress } from './AdvisorProgress';
import { PracticeHistory } from './PracticeHistory';
import { useLiveEvent } from '../../../../shared/realtime/useLiveEvent';
import { useLoad } from '../../../../shared/hooks/useLoad';
import './advisorProgress.css';
import { practiceApi } from '../../api/practiceApi';
import { apiErrorNotice } from '../../utils/practiceNotices';
import { NoticeDialog } from '../../../../shared/components/common/NoticeDialog';
import { authApi } from '../../../../shared/api/authApi';
import { ErrorState } from '../../../../shared/components/common/ErrorState';

const trainingPlanApi = { load: practiceApi.getTrainingPlans };

export function RoleplayView({ scenarios, scenarioStatus, onRetryScenarios, onOpenKnowledge, target }) {
  const [notice, setNotice] = useState(null);
  const [viewMode, setViewMode] = useState('catalog');
  const [activeScenario, setActiveScenario] = useState(null);
  const [activeSession, setActiveSession] = useState(null);
  const attemptRequest = useRef(null);
  const targetedRequest = useRef(null);
  const [targetError, setTargetError] = useState('');
  const [attemptDetail, setAttemptDetail] = useState(null);
  const [detailStatus, setDetailStatus] = useState('idle');
  const [retryingEvaluation, setRetryingEvaluation] = useState(false);
  const [selectedSessionId, setSelectedSessionId] = useState(null);
  const [sourceSelection, setSourceSelection] = useState(null);
  const [history, setHistory] = useState([]);
  const [historyStatus, setHistoryStatus] = useState('loading');
  const [historyError, setHistoryError] = useState('');
  const [historyScenarioId, setHistoryScenarioId] = useState(null);
  const [startError, setStartError] = useState('');
  const [pendingStart, setPendingStart] = useState(null);
  const [initialMode, setInitialMode] = useState('text');
  const [starting, setStarting] = useState(false);
  const [refreshToken, setRefreshToken] = useState(0);
  const progress = useLoad(() => practiceApi.getProgress(), `progress-${refreshToken}`, 'Không tải được tiến độ.');
  const assignmentsLoad = useLoad(() => practiceApi.getAssignments(), `assignments-${refreshToken}`, 'Không thể tải bài được giao.');

  const loadHistory = useCallback(async () => {
    setHistoryStatus('loading');
    setHistoryError('');
    try {
      setHistory(await practiceApi.getHistory());
      setHistoryStatus('ready');
    } catch (error) {
      setHistoryError(apiErrorNotice(error)?.message || apiErrorNotice(error)?.title || 'Vui lòng thử lại.');
      setNotice(apiErrorNotice(error));
      setHistoryStatus('error');
    }
  }, []);

  useEffect(() => {
    let mounted = true;
    practiceApi.getHistory().then((items) => {
      if (mounted) {
        setHistory(items);
        setHistoryStatus('ready');
      }
    }).catch((error) => {
      if (mounted) {
        setHistoryError(apiErrorNotice(error)?.message || apiErrorNotice(error)?.title || 'Vui lòng thử lại.');
        setNotice(apiErrorNotice(error));
        setHistoryStatus('error');
      }
    });
    return () => { mounted = false; };
  }, []);

  const latestByScenario = useMemo(() => {
    const latest = {};
    for (const attempt of history) {
      if (!latest[attempt.scenario_id]) latest[attempt.scenario_id] = attempt;
    }
    return latest;
  }, [history]);

  // Entry points open the mode chooser first; the session starts once a mode is picked.
  const requestStartScenario = (scenarioId, assignmentId = null) => {
    if (starting || !scenarios.some((item) => item.scenario_id === scenarioId)) return;
    setPendingStart({ scenarioId, assignmentId });
  };

  const startWithMode = (choice) => {
    if (!pendingStart) return;
    const { scenarioId, assignmentId, targeted } = pendingStart;
    setPendingStart(null);
    if (targeted) void startTargeted(targeted, choice);
    else handleStartScenario(scenarioId, assignmentId, choice);
  };

  const handleStartScenario = async (scenarioId, assignmentId = null, mode = 'text') => {
    const scen = scenarios.find((s) => s.scenario_id === scenarioId);
    if (!scen || starting) return;
    setInitialMode(mode);
    setActiveScenario(scen);
    setStartError('');
    setStarting(true);
    try {
      const sessionView = await practiceApi.startSession(scen.scenario_id, assignmentId);
      setActiveSession(sessionView);
      setViewMode('room');
    } catch (error) {
      setStartError(apiErrorNotice(error)?.message || apiErrorNotice(error)?.title || 'Vui lòng thử lại.');
      setNotice(apiErrorNotice(error));
    } finally {
      setStarting(false);
    }
  };

  const startTargeted = async (focus, mode) => {
    if (targetedRequest.current?.running) return;
    const request = targetedRequest.current?.source === focus.source_session_id
      ? targetedRequest.current : { source: focus.source_session_id, id: crypto.randomUUID() };
    targetedRequest.current = { ...request, running: true };
    setTargetError('');
    setStarting(true);
    try {
      const session = await practiceApi.startTargeted(request.source, request.id);
      if (targetedRequest.current?.id !== request.id) return;
      targetedRequest.current = null;
      setInitialMode(mode);
      setActiveSession(session);
      setViewMode('room');
    } catch (error) {
      if (targetedRequest.current?.id !== request.id) return;
      targetedRequest.current = request;
      setTargetError(apiErrorNotice(error)?.message || 'Chưa thể bắt đầu. Bạn có thể thử lại.');
    } finally {
      setStarting(false);
    }
  };

  const handleFinishSession = (resultView) => {
    openAttempt(resultView.session_id);
    loadHistory();
    setRefreshToken((value) => value + 1);
  };

  const handleBackToCatalog = () => {
    setViewMode('catalog');
    setActiveSession(null);
    attemptRequest.current = null;
    targetedRequest.current = null;
    setTargetError('');
    setAttemptDetail(null);
    loadHistory();
    setRefreshToken((value) => value + 1);
  };

  const openAttempt = async (sessionId, evidence = null) => {
    const request = {};
    attemptRequest.current = request;
    setHistoryScenarioId(null);
    setTargetError('');
    setSelectedSessionId(sessionId);
    setSourceSelection(evidence);
    setDetailStatus('loading');
    setViewMode('attempt');
    try {
      const detail = await practiceApi.getAttempt(sessionId);
      if (attemptRequest.current !== request) return;
      setAttemptDetail(detail);
      setActiveScenario(scenarios.find((s) => s.scenario_id === detail.attempt.scenario_id) || null);
      setDetailStatus('ready');
    } catch (error) {
      if (attemptRequest.current !== request) return;
      setStartError(apiErrorNotice(error)?.message || apiErrorNotice(error)?.title || 'Vui lòng thử lại.');
      setNotice(apiErrorNotice(error));
      setDetailStatus('error');
    }
  };

  const openTarget = useEffectEvent((sessionId) => openAttempt(sessionId));
  const targetRef = useRef(null);
  useEffect(() => {
    if (!target?.sessionId || targetRef.current === target) return undefined;
    let active = true;
    queueMicrotask(() => {
      if (!active) return;
      targetRef.current = target;
      void openTarget(target.sessionId);
    });
    return () => { active = false; };
  }, [target]);

  useLiveEvent((event) => {
    if (event.event_type === 'live.ready' || (event.event_type === 'practice.changed' &&
      ['assignment', 'evaluating', 'failed', 'evaluated', 'reviewed'].includes(event.payload.state))) {
      if (viewMode !== 'room') void loadHistory();
      setRefreshToken((value) => value + 1);
      if (viewMode === 'attempt' && (event.event_type === 'live.ready' || event.entity_id === selectedSessionId)) {
        const request = attemptRequest.current;
        practiceApi.getAttempt(selectedSessionId).then((detail) => {
          if (attemptRequest.current === request) setAttemptDetail(detail);
        }).catch(() => {});
      }
    }
  });

  const retryFailedEvaluation = async () => {
    if (!attemptDetail || retryingEvaluation) return;
    setRetryingEvaluation(true);
    try {
      await practiceApi.finishSession(attemptDetail.attempt.session_id);
      setAttemptDetail(await practiceApi.getAttempt(attemptDetail.attempt.session_id));
      await loadHistory();
    } catch (error) {
      console.debug('Practice evaluation failed', { code: error.code, status: error.status });
      setNotice(apiErrorNotice(error));
    } finally {
      setRetryingEvaluation(false);
    }
  };

  const scenarioNames = useMemo(
    () => Object.fromEntries(scenarios.map((item) => [item.scenario_id, item.title])),
    [scenarios],
  );
  const approvedCount = progress.data?.approved_sessions;
  const visibleHistory = historyScenarioId ? history.filter((item) => item.scenario_id === historyScenarioId) : history;

  return (
    <div>
      {pendingStart && <ModeChooserDialog onClose={() => setPendingStart(null)} onChoose={startWithMode} />}
      <NoticeDialog notice={notice} onClose={() => setNotice(null)} onAction={async (id) => {
        setNotice(null);
        if (id === 'retry_finish') await retryFailedEvaluation();
        if (id === 'login') { try { await authApi.logout(); } finally { window.location.reload(); } }
      }} />
      {scenarioStatus === 'loading' && <p>Đang tải tình huống từ backend...</p>}
      {scenarioStatus === 'error' && <ErrorState message="Không tải được tình huống từ backend." onRetry={onRetryScenarios} />}
      {viewMode === 'catalog' && startError && <ErrorState message={startError} onRetry={() => handleStartScenario(activeScenario?.scenario_id, null, initialMode)} />}
      {viewMode === 'catalog' && (
        <div className="ap-page">
          <div className="ap-title">
            <div>
            <h1>Phòng luyện tập</h1>
            {approvedCount != null && (
              <p>{approvedCount} bài đã được quản lý duyệt. Điểm bên dưới chỉ tính các bài đó.</p>
            )}
            </div>
            <p className="ap-knowledge-tip">
              <Lightbulb size={16} aria-hidden="true" />
              <span>Để tư vấn tốt hơn, hãy ôn lại <button type="button" onClick={onOpenKnowledge}>Kho kiến thức</button>.</span>
            </p>
          </div>
          <div className="ap-top">
            <AdvisorProgress progress={progress} />
            <AdvisorAssignmentsView
              scenarios={scenarios}
              assignments={assignmentsLoad.data || []}
              status={assignmentsLoad.status}
              error={assignmentsLoad.error}
              onReload={assignmentsLoad.reload}
              onStart={(assignment) => requestStartScenario(assignment.scenario_id, assignment.assignment_id)}
            />
          </div>
          <TrainingPlans assignments={assignmentsLoad.data || []} refreshToken={refreshToken} api={trainingPlanApi} />
          <ScenarioCatalog
            scenarios={scenarios}
            onStartScenario={requestStartScenario}
            onOpenHistory={setHistoryScenarioId}
            latestByScenario={latestByScenario}
            progressScenarios={progress.data?.scenarios || null}
            assignments={assignmentsLoad.data || []}
            starting={starting}
            onRefresh={onRetryScenarios}
          />
          <div className="ap-lower ap-lower--single">
            <PracticeHistory
              history={history}
              status={historyStatus}
              error={historyError}
              onRetry={loadHistory}
              onSelectSession={openAttempt}
              scenarioNames={scenarioNames}
            />
          </div>
        </div>
      )}
      {viewMode === 'room' && (
        <PracticeRoom key={activeSession.session_id} initialMode={initialMode} scenario={activeScenario} session={activeSession} onFinish={handleFinishSession} onSavedAttempt={openAttempt} onExit={handleBackToCatalog} />
      )}
      {viewMode === 'attempt' && (
        <div className="ap-page">
          <button type="button" className="ap-back" onClick={handleBackToCatalog}>Về thư viện tình huống</button>
          {detailStatus === 'loading' && <p className="ap-state" role="status">Đang tải phiên luyện tập…</p>}
          {detailStatus === 'error' && <ErrorState message={startError} onRetry={() => openAttempt(selectedSessionId)} />}
          {detailStatus === 'ready' && attemptDetail && (
            <>
              {!attemptDetail.ai_evaluation.result && attemptDetail.session.termination_status !== 'active' ? (
                <>
                <TrainingTranscript messages={attemptDetail.session.messages || []} />
                <div role="alert" className="ap-card">
                  <p>{attemptDetail.attempt.evaluation_status === 'pending'
                    ? 'Hội thoại đã lưu. Nếu việc chấm điểm bị gián đoạn, bạn có thể thử lại.'
                    : 'Phiên này đã lưu nhưng chấm điểm thất bại.'}</p>
                  <button type="button" className="ap-btn ap-btn--primary" onClick={retryFailedEvaluation} disabled={retryingEvaluation}>
                    {retryingEvaluation ? 'Đang chấm điểm lại…' : 'Thử chấm điểm lại'}
                  </button>
                </div>
                </>
              ) : (attemptDetail.session.termination_status === 'active' && !attemptDetail.ai_evaluation.result ? (
                <TrainingTranscript messages={attemptDetail.session.messages || []} />
              ) : (
                <EvaluationScorecard
                  key={selectedSessionId}
                  initialSelection={sourceSelection}
                  result={{ ...attemptDetail.ai_evaluation, result: attemptDetail.manager_review?.approved_result || attemptDetail.ai_evaluation.result }}
                  scenario={activeScenario}
                  generalComment={attemptDetail.manager_review?.general_comment || null}
                  onRetry={() => requestStartScenario(attemptDetail.attempt.scenario_id)}
                  onBackToCatalog={handleBackToCatalog}
                  messages={attemptDetail.session.messages || []}
                  focus={attemptDetail.recommended_focus}
                  comparison={attemptDetail.training_comparison}
                  onOpenSource={openAttempt}
                  onTargetedRetry={(targeted) => setPendingStart({ targeted })}
                  targetedStarting={starting}
                  targetError={targetError}
                  history={<PracticeHistory
                    history={history.filter((item) => item.scenario_id === attemptDetail.attempt.scenario_id && item.session_id !== selectedSessionId)}
                    status={historyStatus} error={historyError} onRetry={loadHistory}
                    onSelectSession={openAttempt} scenarioNames={scenarioNames}
                  />}
                />
              ))}
            </>
          )}
        </div>
      )}
      <HistoryModal
        isOpen={historyScenarioId !== null}
        onClose={() => setHistoryScenarioId(null)}
        attempts={visibleHistory}
        status={historyStatus}
        error={historyError}
        onRetry={loadHistory}
        onSelectSession={openAttempt}
      />
    </div>
  );
}
