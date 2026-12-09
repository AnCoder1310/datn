import { ShieldCheck } from 'lucide-react';
import { ManagerPageHeading } from './ManagerPageHeading';
import { managerApi } from '../api/managerApi';
import { useLiveEvent } from '../../../shared/realtime/useLiveEvent';
import { useLoad } from '../../../shared/hooks/useLoad';
import { DataTable } from '../../../shared/components/common/DataTable';
import { useTableQuery } from '../../../shared/components/common/useTableQuery';

const actions = {
  SCORE_OVERRIDE: 'Sửa điểm AI',
  REVIEW_APPROVED: 'Duyệt bài luyện',
  ASSIGNMENT_CREATED: 'Giao bài tập',
  SCENARIO_CREATED: 'Lưu kịch bản',
  SCENARIO_GENERATED: 'AI sinh kịch bản',
  SCENARIO_DELETED: 'Xóa kịch bản',
};
const dateFormat = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'medium', timeZone: 'Asia/Ho_Chi_Minh' });
const columns = [
  { id: 'time', label: 'Thời gian', sortable: true, value: log => dateFormat.format(new Date(log.created_at)) },
  { id: 'actor', label: 'Người thực hiện', value: log => log.actor_id },
  { id: 'action', label: 'Hành động', required: true, value: log => actions[log.action] || log.action },
  { id: 'detail', label: 'Chi tiết', value: log => log.detail },
  { id: 'target', label: 'Đối tượng', hidden: true, value: log => log.target_id },
];

export function ManagerAuditView() {
  const controls = useTableQuery({ defaultSort: { id: 'time', order: 'desc' } });
  const { query } = controls;
  const getLogs = page => managerApi.getAuditLogs({
    page: page.page, pageSize: page.pageSize, search: page.search, action: page.filters.action,
    dateFrom: page.filters.dateFrom, dateTo: page.filters.dateTo, order: page.sort.order,
  });
  const logs = useLoad(() => getLogs(query), JSON.stringify(query), 'Không thể tải nhật ký kiểm toán.');
  useLiveEvent(({ event_type, payload }) => {
    if (event_type === 'live.ready' || (event_type === 'manager.changed' && payload.state === 'audit')) logs.reload();
  });

  return <>
    <ManagerPageHeading icon={ShieldCheck} title="Nhật ký kiểm toán"
      description="Theo dõi các thao tác duyệt điểm, giao bài và quản lý kịch bản." />
    <section className="md-panel manager-directory">
      <DataTable id="audit" title="Nhật ký kiểm toán" columns={columns} rowKey={row => row.id}
        rows={logs.data?.items} status={logs.isRefreshing ? 'loading' : logs.status} error={logs.error}
        onRefresh={logs.reload} searchLabel="Tìm người thực hiện, mã hoặc nội dung…"
        filters={[{ id: 'action', label: 'Tất cả hành động', options: Object.entries(actions).map(([value, label]) => ({ value, label })) },
          { id: 'dateFrom', label: 'Từ ngày', type: 'date', advanced: true }, { id: 'dateTo', label: 'Đến ngày', type: 'date', advanced: true }]}
        remote={{ controls, total: logs.data?.total_items || 0,
          fetchPage: async page => (await getLogs(page)).items }} />
    </section>
  </>;
}
