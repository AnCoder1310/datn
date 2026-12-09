import { useState } from 'react';
import { LibraryBig } from 'lucide-react';
import { managerApi } from '../api/managerApi';
import { useLoad } from '../../../shared/hooks/useLoad';
import { DataTable } from '../../../shared/components/common/DataTable';
import { DetailDialog } from '../../../shared/components/WorkspacePrimitives';
import { ManagerPageHeading } from './ManagerPageHeading';
import { KnowledgePublication } from './KnowledgePublication';
import { documentTypes } from './knowledgeDocumentTypes';

const validity = { current: 'Đang áp dụng', upcoming: 'Chưa có hiệu lực', expired: 'Đã hết hiệu lực' };

function DocumentDetail({ document, onClose }) {
  const source = useLoad(() => managerApi.getKnowledgeDocument(document.document_id), document.document_id);
  return <DetailDialog title={document.title} onClose={onClose}>
    <dl>
      <dt>Nguồn</dt><dd>{document.source}</dd>
      <dt>Phiên bản</dt><dd>{document.version}</dd>
      <dt>Ngày hiệu lực</dt><dd>{document.effective_date}</dd>
      <dt>Hạn hiệu lực</dt><dd>{document.expiry_date || '—'}</dd>
    </dl>
    {source.status === 'loading' && <p role="status">Đang tải nội dung…</p>}
    {source.error && <p role="alert">{source.error} <button type="button" onClick={source.reload}>Thử lại</button></p>}
    {source.data && <p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{source.data.content}</p>}
  </DetailDialog>;
}

export function ManagerKnowledgeView() {
  const index = useLoad(managerApi.getKnowledgeIndex, 'admin-knowledge');
  const [selected, setSelected] = useState(null);
  return <section className="manager-accounts-page">
    <ManagerPageHeading icon={LibraryBig} title="Kho tri thức" />
    {index.data && <p role="status">{index.data.ready ? 'Chỉ mục sẵn sàng' : 'Chưa xác minh được chỉ mục'} · {index.data.chunk_count} đoạn trong bộ tài liệu</p>}
    <DataTable id="admin-knowledge-documents" title="Tài liệu kho tri thức" rows={index.data?.documents || []}
      status={index.status} error={index.error} onRefresh={index.reload} rowKey={row => row.document_id}
      filters={[{ id: 'kind', label: 'Tất cả loại tài liệu', value: row => row.document_type,
        options: Object.entries(documentTypes).map(([value, label]) => ({ value, label })) }]}
      columns={[
        { id: 'title', label: 'Tài liệu', value: row => row.title, required: true },
        { id: 'kind', label: 'Loại', value: row => documentTypes[row.document_type] },
        { id: 'model', label: 'Dòng xe', value: row => row.product_model },
        { id: 'version', label: 'Phiên bản', value: row => row.version },
        { id: 'effective', label: 'Ngày hiệu lực', value: row => row.effective_date, sortable: true },
        { id: 'status', label: 'Hiệu lực', value: row => validity[row.validity] },
        { id: 'actions', label: 'Thao tác', required: true,
          render: row => <button type="button" onClick={() => setSelected(row)}>Xem tài liệu</button> },
      ]} />
    {selected && <DocumentDetail key={selected.document_id} document={selected} onClose={() => setSelected(null)} />}
    <KnowledgePublication documents={index.data?.documents || []} reloadIndex={index.reload} />
  </section>;
}
