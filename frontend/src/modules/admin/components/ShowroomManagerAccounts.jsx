import { useState } from 'react';
import { managerApi } from '../api/managerApi';
import { useLoad } from '../../../shared/hooks/useLoad';
import { DataTable } from '../../../shared/components/common/DataTable';
import { DetailDialog } from '../../../shared/components/WorkspacePrimitives';

export function ShowroomManagerAccounts({ showrooms }) {
  const accounts = useLoad(managerApi.getShowroomManagers, 'showroom-managers');
  const [editor, setEditor] = useState(null);
  const [feedback, setFeedback] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function save(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const showroomIds = form.getAll('showroom_ids');
    setError('');
    if (!editor.user_id && !showroomIds.length) {
      setError('Chọn ít nhất một showroom.');
      return;
    }
    setBusy(true);
    try {
      if (editor.user_id) {
        await managerApi.saveShowroomManagerScope(editor.user_id, showroomIds);
      } else {
        await managerApi.createShowroomManager({
          username: form.get('username'), display_name: form.get('display_name'),
          password: form.get('password'), showroom_ids: showroomIds,
        });
      }
      setFeedback(editor.user_id ? 'Đã cập nhật quyền showroom.' : 'Đã tạo tài khoản quản lý showroom.');
      setEditor(null);
      accounts.reload();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  const showroomNames = new Map(showrooms.map(room => [room.id, room.name]));
  const available = showrooms.filter(room => room.status === 'active' || editor?.showroom_ids.includes(room.id));
  return <section className="manager-accounts-card">
    <h2>Quản lý showroom</h2>
    <button className="md-btn md-btn--outline" type="button"
      disabled={!showrooms.some(room => room.status === 'active')}
      onClick={() => { setError(''); setEditor({ showroom_ids: [] }); }}>Tạo tài khoản quản lý showroom</button>
    {feedback && <p role="status">{feedback}</p>}
    <DataTable id="showroom-managers" title="Tài khoản quản lý showroom" rows={accounts.data || []}
      status={accounts.status} error={accounts.error} onRefresh={accounts.reload} rowKey={row => row.user_id}
      columns={[
        { id: 'name', label: 'Tên', value: row => row.display_name, required: true },
        { id: 'login', label: 'Tên đăng nhập', value: row => row.username },
        { id: 'showrooms', label: 'Showroom', value: row => row.showroom_ids.map(id => showroomNames.get(id)).filter(Boolean).join(', ') || 'Chưa được cấp quyền' },
        { id: 'action', label: 'Thao tác', required: true, render: row => <button type="button"
          onClick={() => { setError(''); setEditor(row); }}>Sửa quyền showroom</button> },
      ]} />
    {editor && <DetailDialog title={editor.user_id ? 'Sửa quyền showroom' : 'Tạo tài khoản quản lý showroom'}
      onClose={() => { if (!busy) setEditor(null); }}>
      <form className="showroom-editor" onSubmit={save}>
        {!editor.user_id && <div className="showroom-fields">
          <label>Họ tên<input name="display_name" maxLength={200} required /></label>
          <label>Tên đăng nhập<input name="username" maxLength={120} required autoComplete="off" /></label>
          <label>Mật khẩu ban đầu<input name="password" type="password" minLength={12} maxLength={1024} required autoComplete="new-password" /></label>
        </div>}
        {editor.user_id && <p>{editor.display_name}</p>}
        <fieldset className="showroom-members" disabled={busy}>
          <legend>Showroom được cấp quyền</legend>
          {available.map(room => <label key={room.id}>
            <input type="checkbox" name="showroom_ids" value={room.id} defaultChecked={editor.showroom_ids.includes(room.id)} />
            {room.name}
          </label>)}
        </fieldset>
        {error && <p role="alert">{error}</p>}
        <div className="showroom-actions">
          <button className="md-btn md-btn--outline" type="button" disabled={busy} onClick={() => setEditor(null)}>Hủy</button>
          <button className="md-btn md-btn--primary" type="submit" disabled={busy}>Lưu</button>
        </div>
      </form>
    </DetailDialog>}
  </section>;
}
