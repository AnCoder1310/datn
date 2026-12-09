import { RoleGuard } from '../../shared/session/RoleGuard';

/** Customer area. */
export default function CustomerLayout({ children }) {
  return <RoleGuard roles={['customer']}>{children}</RoleGuard>;
}
