import { CRITERION_LABEL, fmtDayMonth, fmtScore } from "../../../../shared/utils/scoreFormat";
import "./advisorProgress.css";

const LIMIT = 10;

function statusOf(item) {
  if (item.review_status === "manager_approved") return { text: "Đã duyệt", ok: true };
  if (item.evaluation_status === "failed") return { text: "Chấm điểm thất bại", ok: false };
  if (item.evaluation_status === "pending") return { text: "Đang chấm điểm", ok: false };
  return { text: "Chờ quản lý duyệt", ok: false };
}

export function PracticeHistory({ history, status, error, onRetry, onSelectSession, scenarioNames }) {
  const rows = [...history]
    .sort((a, b) => new Date(b.completed_at || b.started_at || 0) - new Date(a.completed_at || a.started_at || 0))
    .slice(0, LIMIT);
  return (
    <section className="ap-card ap-card--wide" aria-labelledby="ap-history-h">
      <div className="ap-card-head">
        <div>
          <h2 id="ap-history-h">Lịch sử luyện tập</h2>
          <p className="ap-hint">Bấm một bài để xem lại hội thoại và nhận xét đánh giá.</p>
        </div>
      </div>
      {status === "loading" && <p className="ap-state" role="status">Đang tải lịch sử…</p>}
      {status === "error" && (
        <p className="ap-state ap-state--error" role="alert">
          Không tải được lịch sử: {error || "Vui lòng thử lại."} <button type="button" className="ap-link" onClick={onRetry}>Thử lại</button>
        </p>
      )}
      {status === "ready" && rows.length === 0 && <p className="ap-state">Chưa có phiên luyện tập nào hoàn tất.</p>}
      {status === "ready" && rows.length > 0 && (
        <ul className="ap-history">
          {rows.map((item) => {
            const state = statusOf(item);
            const score = item.approved_score ?? item.ai_score;
            const statusClass = item.review_status === "manager_approved"
              ? "ap-status--approved"
              : item.evaluation_status === "failed"
              ? "ap-status--failed"
              : item.evaluation_status === "pending"
              ? "ap-status--pending"
              : "ap-status--review";

            return (
              <li key={item.session_id} className="ap-history-item">
                <button
                  type="button"
                  className="ap-history-btn"
                  onClick={() => onSelectSession(item.session_id)}
                >
                  <div className="ap-history-main">
                    <strong className="ap-history-title">
                      {scenarioNames[item.scenario_id] || item.scenario_id}
                    </strong>
                    {item.target_criterion && <small>Luyện lại · {CRITERION_LABEL[item.target_criterion]}</small>}
                    <div className="ap-history-meta">
                      <span className="ap-history-date">{fmtDayMonth(item.completed_at || item.started_at)}</span>
                    </div>
                  </div>
                  <div className="ap-history-right">
                    <span className={`ap-history-status-badge ${statusClass}`}>
                      {state.text}
                    </span>
                    <span className="ap-history-score-badge">
                      {score == null ? "—" : (item.approved_score == null ? `AI ${fmtScore(score)}` : `${fmtScore(score)} / 3`)}
                    </span>
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
