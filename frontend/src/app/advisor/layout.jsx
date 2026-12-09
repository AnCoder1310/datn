import { RoleGuard } from '../../shared/session/RoleGuard';

/** Advisor area. */
export default function AdvisorLayout({ children }) {
  return <RoleGuard roles={['advisor']}>{children}</RoleGuard>;
}
