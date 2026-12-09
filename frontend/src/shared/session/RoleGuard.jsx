'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { ChangePasswordView } from '../components/auth/ChangePasswordView';
import { guardDecision } from './roleRoutes';
import { SessionGate } from './SessionGate';
import { useSession } from './SessionProvider';

/**
 * Client-side route guard for a role area. It only decides what to render; every API call is still
 * authorized by the backend. Anonymous visitors go to the sign-in page, other roles to their own area.
 */
export function RoleGuard({ roles, children }) {
  const router = useRouter();
  const { authStatus, sessionError, retry, currentUser, logout, changePassword } = useSession();
  const { allowed, redirect } = guardDecision(authStatus, currentUser, roles);

  useEffect(() => {
    if (redirect) router.replace(redirect);
  }, [redirect, router]);

  if (authStatus === 'authenticated' && currentUser?.must_change_password) {
    return <ChangePasswordView username={currentUser.username} onChangePassword={changePassword} onLogout={logout} />;
  }
  if (!allowed) return <SessionGate status={authStatus} error={sessionError} onRetry={retry} />;
  return children;
}
