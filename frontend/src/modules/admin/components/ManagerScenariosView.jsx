import { ArrowUpRight, Sparkles } from "lucide-react";
import { ManagerPageHeading } from "./ManagerPageHeading";
import { useRef, useState } from "react";
import { managerApi } from "../api/managerApi";
import { useLoad } from "../../../shared/hooks/useLoad";
import { DataTable } from "../../../shared/components/common/DataTable";
import { AdminDialog } from "../../../shared/components/common/AdminDialog";
import { SparkleIcon, CheckCircleIcon, CarIcon } from "../../../shared/components/common/Icons";

const QUICK_PROMPTS = [
  ["Khách đi phố chọn VF 3", "Khách hàng nữ trẻ 27 tuổi muốn mua VF 3 chạy phố thay xe máy điện, lo sợ sạc pin chung cư"],
  ["Gia đình so sánh VF 6", "Khách hàng nam tên An, có gia đình và 2 con nhỏ, phân vân giữa VinFast VF 6 và Mazda CX-5"],
  ["Bác tài cân nhắc xe điện", "Bác tài chạy taxi công nghệ phân vân đổi từ Toyota Vios sang VF 5 Plus để tiết kiệm chi phí sạc"],
];

export function ManagerScenariosView({ onScenariosChanged }) {
  const [prompt, setPrompt] = useState("");
  const [difficulty, setDifficulty] = useState("Medium");
  const [autoSave, setAutoSave] = useState(false);
  const [status, setStatus] = useState("idle"); // idle, generating, saving, saved, error
  const [generatedScenario, setGeneratedScenario] = useState(null);
  const [feedbackMsg, setFeedbackMsg] = useState("");
  const [isEditing, setIsEditing] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleteError, setDeleteError] = useState("");
  const [deleting, setDeleting] = useState(false);
  const pending = useRef(false);
  const { data, status: listStatus, error: listError, reload: loadCustomScenarios } = useLoad(
    async () => {
      const list = await managerApi.getScenarios();
      return (list || []).filter(scenario => scenario.is_custom);
    }, "custom-scenarios", "Không thể tải danh sách kịch bản.",
  );
  const customScenarios = data || [];

  const handleGenerate = async (e) => {
    e?.preventDefault();
    if (!prompt.trim() || pending.current) return;
    pending.current = true;
    setStatus("generating");
    setFeedbackMsg("");
    setIsEditing(false);
    try {
      const scenario = await managerApi.generateScenario(prompt.trim(), difficulty);
      setGeneratedScenario(scenario);
      if (autoSave) {
        setStatus("saving");
        await managerApi.createScenario(scenario);
        setStatus("saved");
        setFeedbackMsg(`Kịch bản "${scenario.title}" đã được lưu và kích hoạt thành công vào phòng luyện tập của tư vấn viên!`);
        loadCustomScenarios();
        onScenariosChanged();
      } else {
        setStatus("generated");
      }
    } catch (err) {
      setFeedbackMsg(err.message || "Không thể tạo kịch bản. Vui lòng thử lại.");
      setStatus("error");
    } finally {
      pending.current = false;
    }
  };

  const handleManualSave = async () => {
    if (!generatedScenario || pending.current) return;
    pending.current = true;
    setStatus("saving");
    try {
      await managerApi.createScenario(generatedScenario);
      setStatus("saved");
      setFeedbackMsg(`Kịch bản "${generatedScenario.title}" đã được lưu và kích hoạt thành công vào phòng luyện tập!`);
      loadCustomScenarios();
      onScenariosChanged();
    } catch (err) {
      setFeedbackMsg(err.message || "Lỗi khi lưu kịch bản.");
      setStatus("error");
    } finally {
      pending.current = false;
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget || pending.current) return;
    pending.current = true;
    setDeleting(true);
    setDeleteError("");
    try {
      await managerApi.deleteScenario(deleteTarget.scenario_id);
      if (generatedScenario?.scenario_id === deleteTarget.scenario_id) {
        setGeneratedScenario(null);
        setStatus("idle");
      }
      setFeedbackMsg(`Đã xóa kịch bản “${deleteTarget.title}”.`);
      setDeleteTarget(null);
      loadCustomScenarios();
      onScenariosChanged();
    } catch (err) {
      setDeleteError(err.message || "Không thể xóa kịch bản.");
    } finally {
      pending.current = false;
      setDeleting(false);
    }
  };

  const updatePersona = (field, value) => {
    if (!generatedScenario) return;
    setGeneratedScenario({
      ...generatedScenario,
      persona: {
        ...generatedScenario.persona,
        [field]: value
      }
    });
  };

  return (
    <section className="manager-scenario-page" aria-labelledby="scenario-gen-title">
      <ManagerPageHeading icon={Sparkles} titleId="scenario-gen-title" title="Kịch bản AI"
        description="Tạo và quản lý kịch bản luyện tập cho đội ngũ." />

      <div className="md-panel manager-scenario-composer">
        <form onSubmit={handleGenerate}>
          <div className="manager-scenario-brief">
            <h2 className="md-panel-title">Tạo kịch bản mới</h2>
            <div className="manager-scenario-input">
              <label htmlFor="scenario-prompt">Mô tả tình huống đào tạo mong muốn:</label>
              <textarea
                id="scenario-prompt"
                rows={5}
                placeholder="Ví dụ: Gia đình có hai con đang phân vân giữa VinFast VF 6 và Mazda CX-5."
                value={prompt}
                onChange={(event) => setPrompt(event.target.value)}
                disabled={status === "generating" || status === "saving"}
              />
            </div>
            <div className="manager-scenario-suggestions" aria-label="Gợi ý tình huống">
              <span>Gợi ý nhanh</span>
              <div>
                {QUICK_PROMPTS.map(([label, suggestion]) => (
                  <button key={label} type="button" title={suggestion}
                    disabled={status === "generating" || status === "saving"}
                    onClick={() => setPrompt(suggestion)}>
                    {label}<ArrowUpRight size={13} aria-hidden="true" />
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="manager-scenario-controls">
            <h3>Tùy chọn tạo</h3>
            <fieldset disabled={status === "generating" || status === "saving"}>
              <legend>Độ khó</legend>
              <div className="manager-scenario-levels">
                {[["Easy", "Cơ bản"], ["Medium", "Tiêu chuẩn"], ["Hard", "Nâng cao"]].map(([value, label]) => (
                  <label key={value}>
                    <input type="radio" name="scenario-difficulty" value={value}
                      checked={difficulty === value} onChange={() => setDifficulty(value)} />
                    <span>{label}</span>
                  </label>
                ))}
              </div>
            </fieldset>

            <label className="manager-scenario-autosave">
              <input type="checkbox" checked={autoSave} onChange={(event) => setAutoSave(event.target.checked)} />
              <span><strong>Tự động lưu và kích hoạt</strong><small>Kịch bản xuất hiện trong phòng luyện tập sau khi tạo.</small></span>
            </label>

            <button type="submit" className="md-btn md-btn--primary"
              disabled={status === "generating" || status === "saving" || !prompt.trim()}>
              <SparkleIcon style={{ width: 16, height: 16 }} />
              {status === "generating" ? "AI đang tạo kịch bản…" : status === "saving" ? "Đang lưu kịch bản…" : "Tạo kịch bản với AI"}
            </button>
          </div>
        </form>

        {status === "error" && (
          <div className="md-state md-state--error" role="alert">
            {feedbackMsg}
          </div>
        )}

        {status === "saved" && (
          <div style={{ marginTop: "16px", padding: "14px", background: "var(--color-white)", color: "var(--color-text-primary)", borderRadius: "8px", fontSize: "13px", border: "1px solid var(--color-border)", display: "flex", alignItems: "center", gap: "10px" }}>
            <CheckCircleIcon style={{ width: 20, height: 20, color: "var(--color-text-primary)", flexShrink: 0 }} />
            <div>
              <strong>Kích hoạt thành công!</strong> {feedbackMsg}
              <div style={{ fontSize: "12px", color: "var(--color-text-secondary)", marginTop: "2px" }}>
                Tư vấn viên có thể mở kịch bản trong <strong>Phòng luyện tập</strong>.
              </div>
            </div>
          </div>
        )}
      </div>

      {generatedScenario && (
        <div className="md-panel manager-scenario-preview">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", borderBottom: "1px solid var(--color-border)", paddingBottom: "14px", marginBottom: "16px", flexWrap: "wrap", gap: "12px" }}>
            <div style={{ flex: 1, minWidth: "min(100%, 260px)" }}>
              <span style={{ display: "inline-block", padding: "2px 8px", background: "var(--color-white)", color: "var(--color-text-primary)", border: "1px solid var(--color-border)", borderRadius: "12px", fontSize: "12px", fontWeight: 600, marginBottom: "6px" }}>
                Mã: {generatedScenario.scenario_id} • Độ khó: {generatedScenario.difficulty}
              </span>
              {isEditing ? (
                <div>
                  <label style={{ display: "block", fontSize: "12px", fontWeight: 600, color: "var(--color-text-secondary)" }}>Tiêu đề kịch bản:</label>
                  <input
                    type="text"
                    value={generatedScenario.title}
                    onChange={(e) => setGeneratedScenario({ ...generatedScenario, title: e.target.value })}
                    style={{ width: "100%", padding: "6px 10px", fontSize: "16px", fontWeight: 600, borderRadius: "4px", border: "1px solid var(--color-aqua-primary)", marginTop: "4px" }}
                  />
                </div>
              ) : (
                <h3 style={{ margin: 0, fontSize: "18px", color: "var(--color-text-primary)" }}>{generatedScenario.title}</h3>
              )}
            </div>
            
            <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
              <button
                type="button"
                className="md-btn md-btn--outline"
                onClick={() => setIsEditing(!isEditing)}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "6px",
                  fontSize: "13px",
                  padding: "8px 14px",
                  background: isEditing ? "var(--color-white)" : "var(--color-surface)",
                  borderColor: isEditing ? "var(--color-aqua-primary)" : "var(--color-border)",
                  color: isEditing ? "var(--color-text-primary)" : "inherit"
                }}
              >
                {isEditing ? "✓ Xong chỉnh sửa" : "✏️ Chỉnh sửa bản nháp"}
              </button>

              <button
                type="button"
                className="md-btn md-btn--primary"
                onClick={handleManualSave}
                disabled={status === "saving"}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "8px",
                  background: "var(--color-aqua-primary)",
                  fontWeight: 600,
                  fontSize: "13px",
                  padding: "8px 16px"
                }}
              >
                <CheckCircleIcon style={{ width: 16, height: 16 }} />
                {status === "saving" ? "Đang lưu..." : status === "saved" ? "✓ Đã Lưu & Kích Hoạt (Bấm để lưu lại)" : "💾 Lưu & Kích Hoạt Kịch Bản"}
              </button>
            </div>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 280px), 1fr))", gap: "16px", fontSize: "13px" }}>
            <div style={{ padding: "14px", background: "var(--color-surface-alt)", borderRadius: "6px", border: isEditing ? "1px dashed var(--color-aqua-primary)" : "1px solid var(--color-border)" }}>
              <h4 style={{ margin: "0 0 10px 0", color: "var(--color-text-primary)", display: "flex", alignItems: "center", gap: "6px" }}>
                <CarIcon style={{ width: 16, height: 16 }} /> Thông tin khách hàng (Persona)
              </h4>
              {isEditing ? (
                <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
                  <div>
                    <label style={{ fontSize: "11px", fontWeight: 600, color: "var(--color-text-secondary)" }}>Họ tên khách:</label>
                    <input
                      type="text"
                      value={generatedScenario.persona.name}
                      onChange={(e) => updatePersona("name", e.target.value)}
                      style={{ width: "100%", padding: "4px 8px", fontSize: "13px", borderRadius: "4px", border: "1px solid var(--color-border)" }}
                    />
                  </div>
                  <div style={{ display: "flex", gap: "8px" }}>
                    <div style={{ flex: 1 }}>
                      <label style={{ fontSize: "11px", fontWeight: 600, color: "var(--color-text-secondary)" }}>Tuổi:</label>
                      <input
                        type="number"
                        value={generatedScenario.persona.age}
                        onChange={(e) => updatePersona("age", Number(e.target.value))}
                        style={{ width: "100%", padding: "4px 8px", fontSize: "13px", borderRadius: "4px", border: "1px solid var(--color-border)" }}
                      />
                    </div>
                    <div style={{ flex: 2 }}>
                      <label style={{ fontSize: "11px", fontWeight: 600, color: "var(--color-text-secondary)" }}>Xe cân nhắc/xe cũ:</label>
                      <input
                        type="text"
                        value={generatedScenario.persona.current_car}
                        onChange={(e) => updatePersona("current_car", e.target.value)}
                        style={{ width: "100%", padding: "4px 8px", fontSize: "13px", borderRadius: "4px", border: "1px solid var(--color-border)" }}
                      />
                    </div>
                  </div>
                  <div>
                    <label style={{ fontSize: "11px", fontWeight: 600, color: "var(--color-text-secondary)" }}>Phong cách giao tiếp:</label>
                    <input
                      type="text"
                      value={generatedScenario.persona.communication_style}
                      onChange={(e) => updatePersona("communication_style", e.target.value)}
                      style={{ width: "100%", padding: "4px 8px", fontSize: "13px", borderRadius: "4px", border: "1px solid var(--color-border)" }}
                    />
                  </div>
                </div>
              ) : (
                <>
                  <p><strong>Họ tên:</strong> {generatedScenario.persona.name} ({generatedScenario.persona.age} tuổi)</p>
                  <p><strong>Xe hiện tại:</strong> {generatedScenario.persona.current_car}</p>
                  <p><strong>Phong cách:</strong> {generatedScenario.persona.communication_style}</p>
                </>
              )}
            </div>

            <div style={{ padding: "14px", background: "var(--color-surface-alt)", borderRadius: "6px", border: isEditing ? "1px dashed var(--color-aqua-primary)" : "1px solid var(--color-border)" }}>
              <h4 style={{ margin: "0 0 10px 0", color: "var(--color-text-primary)" }}>Bối cảnh & Lời mở đầu</h4>
              {isEditing ? (
                <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
                  <div>
                    <label style={{ fontSize: "11px", fontWeight: 600, color: "var(--color-text-secondary)" }}>Lời mở đầu của khách:</label>
                    <textarea
                      rows={2}
                      value={generatedScenario.visible_context}
                      onChange={(e) => setGeneratedScenario({ ...generatedScenario, visible_context: e.target.value })}
                      style={{ width: "100%", padding: "6px 8px", fontSize: "13px", borderRadius: "4px", border: "1px solid var(--color-border)" }}
                    />
                  </div>
                  <div>
                    <label style={{ fontSize: "11px", fontWeight: 600, color: "var(--color-text-secondary)" }}>Mục tiêu tư vấn:</label>
                    <input
                      type="text"
                      value={generatedScenario.training_objective}
                      onChange={(e) => setGeneratedScenario({ ...generatedScenario, training_objective: e.target.value })}
                      style={{ width: "100%", padding: "4px 8px", fontSize: "13px", borderRadius: "4px", border: "1px solid var(--color-border)" }}
                    />
                  </div>
                </div>
              ) : (
                <>
                  <p style={{ fontStyle: "italic", color: "var(--color-text-secondary)" }}>"{generatedScenario.visible_context}"</p>
                  <p><strong>Mục tiêu tư vấn:</strong> {generatedScenario.training_objective}</p>
                </>
              )}
            </div>
          </div>

          <div style={{ marginTop: "16px", padding: "12px", background: "var(--color-surface-alt)", borderRadius: "6px", fontSize: "13px" }}>
            <h4 style={{ margin: "0 0 8px 0", color: "var(--color-text-primary)" }}>Rào cản khách hàng (Objections)</h4>
            {generatedScenario.objections.map((obj, i) => (
              <div key={i} style={{ marginBottom: "8px" }}>
                <p style={{ margin: "0 0 4px 0" }}><strong>Khách nói:</strong> "{obj.objection_text}"</p>
                <p style={{ margin: 0, color: "var(--color-text-primary)" }}><strong>Hướng phản hồi chuẩn:</strong> {obj.ideal_sales_response}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      <section className="md-panel manager-scenario-list manager-directory" aria-label="Kịch bản tùy chỉnh">
        <h2 className="md-panel-title">Kịch bản tùy chỉnh</h2>
        <DataTable id="scenarios" title="Kịch bản tùy chỉnh" rows={customScenarios} rowKey={row => row.scenario_id}
          status={listStatus} error={listError} onRefresh={loadCustomScenarios} empty="Chưa có kịch bản tùy chỉnh."
          searchLabel="Tìm tên, mã hoặc bối cảnh…" filters={[{
            id: 'difficulty', label: 'Tất cả độ khó', value: row => row.difficulty,
            options: [...new Set(customScenarios.map(row => row.difficulty))].sort().map(value => ({ value, label: value })),
          }]}
          columns={[
            { id: 'name', label: 'Kịch bản', required: true, sortable: true, value: row => row.title },
            { id: 'difficulty', label: 'Độ khó', value: row => row.difficulty },
            { id: 'context', label: 'Bối cảnh', value: row => row.visible_context },
            { id: 'id', label: 'Mã kịch bản', hidden: true, value: row => row.scenario_id },
            { id: 'actions', label: 'Thao tác', required: true, render: row => <button type="button"
              className="admin-action-danger" onClick={() => { setDeleteError(""); setDeleteTarget(row); }}>Xóa kịch bản</button> },
          ]} />
      </section>
      {deleteTarget && <AdminDialog title="Xóa kịch bản" onClose={() => setDeleteTarget(null)} busy={deleting}>
        <p>Bạn đang xóa <strong>{deleteTarget.title}</strong> khỏi danh sách luyện tập.</p>
        {deleteError && <p role="alert" className="admin-table-error">{deleteError}</p>}
        <div className="admin-dialog-actions">
          <button type="button" className="md-btn md-btn--outline" disabled={deleting} onClick={() => setDeleteTarget(null)}>Hủy</button>
          <button type="button" className="md-btn md-btn--danger" disabled={deleting} onClick={handleDelete}>
            {deleting ? 'Đang xóa…' : 'Xác nhận xóa'}
          </button>
        </div>
      </AdminDialog>}
    </section>
  );
}
