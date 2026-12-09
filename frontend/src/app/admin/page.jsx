import AdminWorkspace from '../../modules/admin/AdminWorkspace';
import { RoleGuard } from '../../shared/session/RoleGuard';

export default function AdminPage() {
  return <RoleGuard roles={['manager']}><AdminWorkspace /></RoleGuard>;
}
