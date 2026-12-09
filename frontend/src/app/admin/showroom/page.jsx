import ShowroomManagerWorkspace from '../../../modules/admin/showroom/ShowroomManagerWorkspace';
import { RoleGuard } from '../../../shared/session/RoleGuard';

export default function ShowroomManagerPage() {
  return <RoleGuard roles={['showroom_manager']}><ShowroomManagerWorkspace /></RoleGuard>;
}
