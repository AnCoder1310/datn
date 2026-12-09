import { useId, useState } from 'react';
import { managerApi } from '../api/managerApi';
import { useLoad } from '../../../shared/hooks/useLoad';
import { DataTable } from '../../../shared/components/common/DataTable';
import { DetailDialog } from '../../../shared/components/WorkspacePrimitives';
import { documentTypes } from './knowledgeDocumentTypes';
import './knowledgePublication.css';

const labels = { draft: 'Bản nháp', approved: 'Đã duyệt', rejected: 'Đã từ chối', published: 'Đã phát hành' };

function DraftForm({ id, proposal, documents, busy, onSave }) {
  const draft = proposal.document || {};
  const [content, setContent] = useState(draft.content || '');
  const [kind, setKind] = useState(draft.document_type || 'product_specs');
  const [model, setModel] = useState(draft.product_model || '');
  const [policy, setPolicy] = useState(draft.policy_type || '');
  const [fileError, setFileError] = useState('');

  async function read(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setFileError('');
    if (file.size > 200000) {
      setFileError('Chọn tệp văn bản dưới 200 KB.');
      return;
    }
    try {
      const body = await file.text();
      if (body.length > 50000 || body.includes('\0')) throw new Error();
      setContent(body);
    } catch {
      setFileError('Tệp cần là văn bản TXT hoặc Markdown có tối đa 50.000 ký tự.');
    }
  }

  function submit(event) {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    for (const field of ['policy_type', 'competitor_model', 'expiry_date', 'replaces_id']) {
      if (!data[field]?.trim()) data[field] = null;
    }
    if (proposal.proposal_id) data.revision = proposal.revision;
    onSave(data);
  }

  return <form id={id} className="knowledge-draft" onSubmit={submit}>
    <fieldset disabled={busy}>
      <legend>Thông tin tài liệu</legend>
      <div className="knowledge-draft-grid">
        <label className="knowledge-draft-wide">Tiêu đề<input name="title" maxLength={200} required defaultValue={draft.title} /></label>
        <label>Loại tài liệu<select name="document_type" value={kind} onChange={event => setKind(event.target.value)}>
          {Object.entries(documentTypes).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select></label>
        <label>Dòng xe<input name="product_model" list="knowledge-models" maxLength={80} required
          value={model} onChange={event => setModel(event.target.value)} /></label>
        <datalist id="knowledge-models">{[...new Set(documents.map(doc => doc.product_model))].map(model =>
          <option key={model} value={model} />)}</datalist>
        <label>Nhóm chính sách<input name="policy_type" maxLength={80} required={kind === 'policy'}
          value={policy} onChange={event => setPolicy(event.target.value)} /></label>
        <label>Mẫu xe đối chiếu<input name="competitor_model" maxLength={80} defaultValue={draft.competitor_model || ''} /></label>
        <label>Phiên bản<input name="version" maxLength={40} required defaultValue={draft.version} /></label>
        <label>Tài liệu được thay thế<select key={kind} name="replaces_id"
          defaultValue={kind === draft.document_type ? draft.replaces_id || '' : ''}
          onChange={event => {
            const selected = documents.find(doc => doc.document_id === event.target.value);
            if (selected) {
              setModel(selected.product_model);
              setPolicy(selected.publication_policy_type || '');
            }
          }}>
          <option value="">Tài liệu mới</option>
          {documents.filter(doc => doc.document_type === kind && doc.validity !== 'expired').map(doc =>
            <option key={doc.document_id} value={doc.document_id}>{doc.title} · {doc.product_model} · {doc.version}</option>)}
        </select></label>
        <label className="knowledge-draft-wide">Đường dẫn nguồn chính thức<input type="url" name="source" required defaultValue={draft.source} placeholder="https://" /></label>
        <label>Ngày hiệu lực<input type="date" name="effective_date" required defaultValue={draft.effective_date} /></label>
        <label>Ngày hết hiệu lực<input type="date" name="expiry_date" required={kind === 'promotion'} defaultValue={draft.expiry_date || ''} /></label>
      </div>
    </fieldset>
    <fieldset disabled={busy}>
      <legend>Nội dung</legend>
      <div className="knowledge-draft-content">
        <label>Nhập từ tệp TXT hoặc Markdown<input type="file" accept=".txt,.md,text/plain,text/markdown"
          aria-invalid={fileError ? true : undefined} aria-describedby={fileError ? `${id}-file-error` : undefined}
          onChange={event => { void read(event); }} /></label>
        {fileError && <p id={`${id}-file-error`} role="alert">{fileError}</p>}
        <label>Nội dung đã đối chiếu nguồn<textarea name="content" rows={7} required maxLength={50000}
          value={content} onChange={event => setContent(event.target.value)} /></label>
      </div>
    </fieldset>
  </form>;
}

export function KnowledgePublication({ documents, reloadIndex }) {
  const draftFormId = useId();
  const proposals = useLoad(managerApi.getKnowledgeProposals, 'knowledge-proposals');
  const [panel, setPanel] = useState(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const proposal = panel?.proposal;
  const editing = panel?.mode === 'edit';

  async function execute(action, pending, onSuccess) {
    setError('');
    setNotice('');
    setBusy(pending);
    try {
      onSuccess(await action());
    } catch (failure) {
      setError(failure.message || 'Chưa thể thực hiện thao tác.');
    } finally {
      setBusy('');
    }
  }

  function open(id) {
    void execute(() => managerApi.getKnowledgeProposal(id), 'Đang tải…',
      result => setPanel({ proposal: result, mode: 'review' }));
  }

  function finish(result, message) {
    setPanel({ proposal: result, mode: 'review' });
    setNotice(message);
    proposals.reload();
  }

  return <section className="manager-accounts-card">
    <h2>Cập nhật tài liệu</h2>
    <button type="button" className="md-btn md-btn--primary" disabled={Boolean(busy)}
      onClick={() => { setError(''); setNotice(''); setPanel({ mode: 'edit', proposal: {} }); }}>Nhập bản nháp</button>
    {!panel && error && <p role="alert">{error}</p>}
    <DataTable id="knowledge-proposals" title="Các bản cập nhật tài liệu" rows={proposals.data || []}
      status={proposals.status} error={proposals.error} onRefresh={proposals.reload} rowKey={row => row.proposal_id}
      columns={[
        { id: 'title', label: 'Tài liệu', value: row => row.document.title, required: true },
        { id: 'version', label: 'Phiên bản', value: row => row.document.version },
        { id: 'effective', label: 'Ngày hiệu lực', value: row => row.document.effective_date },
        { id: 'state', label: 'Trạng thái', value: row => labels[row.state] },
        { id: 'actions', label: 'Thao tác', required: true, render: row =>
          <button type="button" disabled={Boolean(busy)} onClick={() => open(row.proposal_id)}>Mở bản cập nhật</button> },
      ]} />
    {panel && <DetailDialog title={editing ? 'Soạn bản nháp' : proposal.document.title}
      className={editing ? 'knowledge-draft-dialog' : undefined}
      onClose={() => { if (!busy) setPanel(null); }}
      footer={editing && <div className="knowledge-draft-actions">
        <button className="md-btn md-btn--outline" type="button" disabled={Boolean(busy)} onClick={() => setPanel(null)}>Hủy</button>
        <button className="md-btn md-btn--primary" type="submit" form={draftFormId} disabled={Boolean(busy)}>Lưu bản nháp</button>
      </div>}>
      {busy && <p role="status">{busy}</p>}
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {editing ? <DraftForm id={draftFormId} proposal={proposal} documents={documents} busy={Boolean(busy)}
        onSave={data => void execute(() => managerApi.saveKnowledgeProposal(proposal.proposal_id, data), 'Đang lưu…',
          result => finish(result, 'Đã lưu bản nháp.'))} /> : <>
        <p>{labels[proposal.state]} · Phiên bản {proposal.document.version} · {proposal.document.effective_date}</p>
        <p style={{ overflowWrap: 'anywhere' }}>Nguồn <a href={proposal.document.source}
          target="_blank" rel="noreferrer">{proposal.document.source}</a></p>
        {proposal.document.replaces_id && <p>Thay thế {documents.find(doc => doc.document_id === proposal.document.replaces_id)?.title || proposal.document.replaces_id}</p>}
        {proposal.review_note && <p>Ghi chú duyệt: {proposal.review_note}</p>}
        <p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{proposal.document.content}</p>
        {proposal.state === 'draft' && <button type="button" disabled={Boolean(busy)} onClick={() => {
          setError(''); setPanel({ proposal, mode: 'edit' });
        }}>Sửa bản nháp</button>}
        {proposal.state !== 'published' && <form key={proposal.revision} className="showroom-fields" onSubmit={event => {
          event.preventDefault();
          const fields = new FormData(event.currentTarget);
          const decision = event.nativeEvent.submitter?.value;
          if (!decision) return;
          void execute(() => managerApi.reviewKnowledgeProposal(proposal.proposal_id, {
            decision, note: fields.get('note'), revision: proposal.revision,
          }), 'Đang lưu quyết định…', result => finish(result, 'Đã lưu quyết định.'));
        }}>
          <label>{proposal.state === 'draft' ? 'Ghi chú đối chiếu nguồn và hiệu lực' : 'Lý do trả về nháp'}
            <textarea name="note" maxLength={400} required /></label>
          <div className="showroom-actions">
            {proposal.state === 'draft' ? <>
              <button className="md-btn md-btn--primary" value="approve" type="submit" disabled={Boolean(busy)}>Duyệt</button>
              <button className="md-btn md-btn--outline" value="reject" type="submit" disabled={Boolean(busy)}>Từ chối</button>
            </> : <button className="md-btn md-btn--outline" value="reopen" type="submit" disabled={Boolean(busy)}>Trả về nháp</button>}
          </div>
        </form>}
        {proposal.state === 'approved' && <button className="md-btn md-btn--primary" type="button" disabled={Boolean(busy)}
          onClick={() => void execute(() => managerApi.publishKnowledgeProposal(proposal.proposal_id, proposal.revision),
            'Đang tạo và kiểm tra chỉ mục mới…', result => {
              finish(result, 'Đã phát hành cho Copilot.');
              reloadIndex();
            })}>Phát hành cho Copilot</button>}
        {error && <button type="button" disabled={Boolean(busy)} onClick={() => open(proposal.proposal_id)}>Tải lại trạng thái</button>}
      </>}
    </DetailDialog>}
  </section>;
}
