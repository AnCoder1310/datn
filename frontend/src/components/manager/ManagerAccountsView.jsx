import { ManagerPageHeading } from './ManagerPageHeading';
import { liveApi } from '../../api/liveApi';
import { useLiveEvent } from '../../realtime/useLiveEvent';
import { useRef, useState } from 'react';
import {
  Bell,
  CheckCircle2,
  ChevronDown,
  KeyRound,
  Plus,
  User,
  UserPlus,
  UsersRound,
} from 'lucide-react';
import { DataTable } from '../common/DataTable';
import { AdminDialog } from '../common/AdminDialog';
import { managerApi } from '../../api/managerApi';
import { useLoad } from '../../hooks/useLoad';
import { fmtScore } from '../../utils/scoreFormat';

const activityLabel = { available: 'Đang online · Sẵn sàng', busy: 'Đang online · Đang bận',
  roleplay: 'Đang online · Luyện tập', conversation: 'Đang online · Đang tư vấn' };

function NoticeForm({ advisors }) {
  const [status, setStatus] = useState('');
  const pending = useRef(null);
  async function submitNotice(event) {
    event.preventDefault();
    if (pending.current?.busy) return;
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    const key = JSON.stringify(values);
    const id = pending.current?.key === key ? pending.current.id : crypto.randomUUID();
    pending.current = { key, id, busy: true };
    setStatus('Đang gửi…');
    try {
      await liveApi.announce({ ...values, request_id: id });
      pending.current = null;
      form.reset();
      setStatus('Đã gửi thông báo.');
    } catch (error) {
      pending.current.busy = false;
      setStatus(error.message);
    }
  }
  return <details className="manager-accounts-card manager-notice">
    <summary><Bell size={17} aria-hidden="true" /><span>Gửi thông báo cho tư vấn viên</span><ChevronDown size={16} aria-hidden="true" /></summary>
    <form className="manager-account-form" onSubmit={submitNotice}>
      <label>Tư vấn viên <select name="advisor_id" required>
        <option value="">Chọn tư vấn viên</option>
        {advisors.map((advisor) => <option value={advisor.advisor_id} key={advisor.advisor_id}>{advisor.display_name}</option>)}
      </select></label>
      <label>Tiêu đề <input name="title" required maxLength={160} /></label>
      <label>Nội dung <textarea name="body" required maxLength={1000} /></label>
      <button type="submit" className="md-btn md-btn--primary" disabled={status === 'Đang gửi…'}>Gửi thông báo</button>
      <p role="status">{status}</p>
    </form>
  </details>;
}

export function ManagerAccountsView() {
  const [displayName, setDisplayName] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [status, setStatus] = useState('idle');
  const [error, setError] = useState('');
  const [created, setCreated] = useState(null);
  const [showCreate, setShowCreate] = useState(false);
  const [showroomId, setShowroomId] = useState('');
  const showrooms = useLoad(managerApi.getShowrooms, 'account-showrooms');
  const routing = useLoad(() => managerApi.getAssignmentOverview({ pageSize: 1 }), 'account-routing');

  const { data, status: listStatus, error: listError, reload: loadAdvisors } = useLoad(
    managerApi.getAdvisors, 'advisor-accounts', 'Không thể tải danh sách tư vấn viên.',
  );
  const presence = useLoad(liveApi.presence, 'advisor-presence');
  useLiveEvent(({ event_type, payload }) => {
    const ready = event_type === 'live.ready';
    if (ready || event_type === 'presence.changed') presence.reload();
    if (ready || (event_type === 'manager.changed' && ['practice', 'account'].includes(payload.state))) loadAdvisors();
    if (ready || (event_type === 'manager.changed' && ['lead', 'practice', 'account'].includes(payload.state))) {
      routing.reload();
      showrooms.reload();
    }
  });
  const advisors = data || [];
  const activeShowrooms = (showrooms.data || []).filter(room => room.status === 'active');
  const routingById = Object.fromEntries((routing.data?.advisors || []).map(item => [item.id, item]));
  const creating = useRef(false);
  const [editing, setEditing] = useState(null);
  const [editName, setEditName] = useState('');
  const [editError, setEditError] = useState('');
  const [editBusy, setEditBusy] = useState(false);
  const [editSuccess, setEditSuccess] = useState('');
  const renameBusy = useRef(false);

  async function rename(event) {
    event.preventDefault();
    if (renameBusy.current || !editName.trim()) return;
    renameBusy.current = true;
    setEditBusy(true);
    setEditError('');
    try {
      await managerApi.renameAdvisor(editing.advisor_id, editName.trim());
      setEditSuccess('Đã cập nhật tên tư vấn viên.');
      setEditing(null);
      loadAdvisors();
    } catch (failure) {
      setEditError(failure.message || 'Không thể cập nhật tên tư vấn viên.');
    } finally {
      renameBusy.current = false;
      setEditBusy(false);
    }
  }

  const submit = async (event) => {
    event.preventDefault();
    if (creating.current) return;
    setError('');
    setCreated(null);
    if (!displayName.trim() || !username.trim() || password.length < 12) {
      setError('Vui lòng nhập họ tên, tên đăng nhập và mật khẩu ít nhất 12 ký tự.');
      return;
    }
    creating.current = true;
    setStatus('saving');
    try {
      const account = await managerApi.createAdvisor({
        displayName: displayName.trim(),
        username: username.trim(),
        password,
        showroomIds: showroomId ? [showroomId] : [],
      });
      setCreated({ ...account, showroom: activeShowrooms.find(room => room.id === showroomId)?.name });
      setShowCreate(false);
      setDisplayName('');
      setUsername('');
      setPassword('');
      setShowroomId('');
      setStatus('ready');

      loadAdvisors();
      showrooms.reload();
      routing.reload();
    } catch (createError) {
      setError(
        createError.status === 409
          ? 'Tên đăng nhập này đã tồn tại. Vui lòng chọn tên khác.'
          : createError.message || 'Không thể tạo tài khoản. Vui lòng thử lại.'
      );
      setStatus('error');
    } finally {
      creating.current = false;
    }
  };

  const online = row => activityLabel[presence.data?.[row.advisor_id]];
  const columns = [
    { id: 'name', label: 'Tư vấn viên', required: true, sortable: true, value: row => row.display_name },
    { id: 'username', label: 'Tên đăng nhập', sortable: true, value: row => row.username },
    { id: 'id', label: 'Mã tài khoản', hidden: true, value: row => row.advisor_id },
    { id: 'showrooms', label: 'Showroom', value: row => routing.data
      ? routingById[row.advisor_id]?.showrooms?.join(', ') || 'Chưa gán showroom' : 'Chưa rõ' },
    { id: 'qualified', label: 'Nhận khách thật', value: row => routing.status !== 'ready' ? 'Chưa rõ'
      : routingById[row.advisor_id]?.qualified ? 'Đủ điều kiện' : 'Chưa đủ điều kiện' },
    { id: 'sessions', label: 'Bài luyện', sortable: true, value: row => row.completed_sessions || 0 },
    { id: 'average', label: 'Điểm TB', sortable: true, value: row => row.average_score,
      render: row => row.average_score == null ? '—' : `${fmtScore(row.average_score)} / 3` },
    { id: 'presence', label: 'Trực tuyến', value: row => presence.status === 'ready' ? online(row) || 'Ngoại tuyến' : 'Chưa rõ' },
    { id: 'actions', label: 'Thao tác', required: true, render: row => <button type="button" onClick={() => {
      setEditName(row.display_name); setEditError(''); setEditSuccess(''); setEditing(row);
    }}>Sửa tên</button> },
  ];

  return (
    <div className="manager-accounts-page">
      <ManagerPageHeading icon={UsersRound} title="Quản lý tài khoản đội ngũ"
        description="Cấp quyền và quản lý tài khoản tư vấn viên.">
        <button type="button" className="md-btn md-btn--primary" aria-expanded={showCreate}
          onClick={() => setShowCreate(value => !value)} disabled={status === 'saving'}>
          <Plus size={17} aria-hidden="true" /> {showCreate ? 'Ẩn biểu mẫu' : 'Tạo tài khoản tư vấn viên'}
        </button>
      </ManagerPageHeading>

      {created && <div className="manager-account-success-banner" role="status">
        <CheckCircle2 size={16} aria-hidden="true" />
        <span>Đã tạo <strong>{created.display_name}</strong> ({created.username}){created.showroom && <> tại <strong>{created.showroom}</strong></>}.
          Tư vấn viên cần đổi mật khẩu ở lần đăng nhập đầu và có bài luyện tập được duyệt đạt trước khi khách hàng chọn được.</span>
      </div>}
      <NoticeForm advisors={advisors} />


      <div className={`manager-accounts-grid admin-accounts-layout${showCreate ? " has-editor" : ""}`}>
        <section className="manager-accounts-card manager-account-list-card manager-directory">
          <div className="manager-accounts-card-head is-between">
            <div className="manager-card-head-title">
              <UsersRound size={18} className="manager-card-icon" />
              <div>
                <h2>Danh sách tư vấn viên ({advisors.length})</h2>
                <p>{presence.status === 'ready' ? `${Object.keys(presence.data || {}).length} trực tuyến` : 'Đang cập nhật trạng thái'}</p>
              </div>
            </div>

          </div>
          <DataTable id="accounts" title="Danh sách tư vấn viên" rows={advisors} columns={columns} rowKey={row => row.advisor_id}
            status={listStatus} error={listError} onRefresh={loadAdvisors} empty="Chưa có tài khoản tư vấn viên."
            searchLabel="Tìm theo họ tên, tên đăng nhập hoặc mã…"
            filters={presence.status === 'ready' ? [{ id: 'presence', label: 'Tất cả trạng thái trực tuyến',
              options: [{ value: 'online', label: 'Trực tuyến' }, { value: 'offline', label: 'Ngoại tuyến' }],
              value: row => online(row) ? 'online' : 'offline' }] : []} />
        </section>
        {showCreate && <section className="manager-accounts-card manager-account-form-card">
          <div className="manager-accounts-card-head">
            <div className="manager-card-head-title">
              <UserPlus size={18} className="manager-card-icon" />
              <div>
                <h2>Tạo tài khoản mới</h2>
                <p>Cấp quyền truy cập vai trò Tư vấn viên (Advisor)</p>
              </div>
            </div>
          </div>

          {error && (
            <div className="manager-queue-error" role="alert">
              {error}
            </div>
          )}

          <form className="manager-account-form" onSubmit={submit}>
            <div className="manager-form-field">
              <label htmlFor="advisor-name">Họ tên tư vấn viên</label>
              <div className="manager-input-wrap">
                <User size={15} className="manager-input-icon" />
                <input
                  id="advisor-name"
                  placeholder="VD: Lê Thu Hà"
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                  autoComplete="off"
                  maxLength={200}
                  disabled={status === 'saving'}
                  required
                />
              </div>
            </div>

            <div className="manager-form-field">
              <label htmlFor="advisor-username">Tên đăng nhập</label>
              <div className="manager-input-wrap">
                <input
                  id="advisor-username"
                  placeholder="VD: advisor.ha"
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  autoComplete="off"
                  maxLength={120}
                  disabled={status === 'saving'}
                  required
                />
              </div>
            </div>

            <div className="manager-form-field">
              <label htmlFor="advisor-password">Mật khẩu khởi tạo</label>
              <div className="manager-input-wrap">
                <KeyRound size={15} className="manager-input-icon" />
                <input
                  id="advisor-password"
                  type="password"
                  placeholder="Tối thiểu 12 ký tự"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="new-password"
                  minLength={12}
                  maxLength={1024}
                  disabled={status === 'saving'}
                  required
                />
              </div>
              <small className="manager-form-hint">
                Tư vấn viên sẽ bắt buộc phải đổi mật khẩu ngay sau lần đăng nhập đầu tiên.
              </small>
            </div>

            <div className="manager-form-field">
              <label htmlFor="advisor-showroom">Showroom làm việc</label>
              <select id="advisor-showroom" value={showroomId} onChange={(event) => setShowroomId(event.target.value)}
                disabled={status === 'saving'}>
                <option value="">Chưa gán (gán sau ở mục Showroom)</option>
                {activeShowrooms.map(room => <option value={room.id} key={room.id}>{room.name}</option>)}
              </select>
              {showrooms.error && <small role="alert">{showrooms.error}{' '}
                <button className="md-link-btn" type="button" onClick={showrooms.reload}>Thử lại</button>
              </small>}
            </div>

            <div className="manager-form-actions">
              <button type="button" className="md-btn md-btn--outline" disabled={status === 'saving'}
                onClick={() => setShowCreate(false)}>Hủy</button>
              <button type="submit" className="md-btn md-btn--primary" disabled={status === 'saving'}>
                {status === 'saving' ? 'Đang tạo…' : 'Tạo tài khoản Advisor'}
              </button>
            </div>
          </form>
        </section>}

      </div>
      {editSuccess && <p role="status" className="admin-success">{editSuccess}</p>}
      {editing && <AdminDialog title="Sửa tên tư vấn viên" busy={editBusy} onClose={() => setEditing(null)}>
        <form onSubmit={rename}>
          <label>Họ tên hiển thị<input value={editName} maxLength={200} required disabled={editBusy}
            onChange={event => setEditName(event.target.value)} /></label>
          {editError && <p role="alert" className="admin-table-error">{editError}</p>}
          <div className="admin-dialog-actions">
            <button type="button" className="md-btn md-btn--outline" onClick={() => setEditing(null)} disabled={editBusy}>Hủy</button>
            <button type="submit" className="md-btn md-btn--primary" disabled={editBusy || !editName.trim()}>
              {editBusy ? 'Đang lưu…' : 'Lưu tên'}
            </button>
          </div>
        </form>
      </AdminDialog>}
    </div>
  );
}
