/**
 * Role areas of the web app. The backend is the authority on what each role may do; these routes
 * only decide which workspace a signed-in user lands on.
 */
export const ROLE_HOME = Object.freeze({
  manager: '/admin',
  showroom_manager: '/admin/showroom',
  advisor: '/advisor',
  customer: '/customer',
});

export const ROLE_AREA = Object.freeze({
  manager: 'admin',
  showroom_manager: 'admin',
  advisor: 'advisor',
  customer: 'customer',
});

export function homeFor(role) {
  return ROLE_HOME[role] || '/';
}

/** Pure routing decision for a role area: render it, wait, or redirect elsewhere. */
export function guardDecision(authStatus, currentUser, roles) {
  const role = currentUser?.role;
  if (authStatus === 'anonymous') return { allowed: false, redirect: '/' };
  if (authStatus !== 'authenticated' || currentUser?.must_change_password) return { allowed: false, redirect: null };
  return roles.includes(role) ? { allowed: true, redirect: null } : { allowed: false, redirect: homeFor(role) };
}
