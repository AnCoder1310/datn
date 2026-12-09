import { RoleGuard } from '../../shared/session/RoleGuard';

/** Admin area: system managers and showroom managers. Each page narrows the role further. */
export default function AdminLayout({ children }) {
  return <RoleGuard roles={['manager', 'showroom_manager']}>{children}</RoleGuard>;
}
