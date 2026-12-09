'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { ChangePasswordView } from '../../shared/components/auth/ChangePasswordView';
import { LoginView } from '../../shared/components/auth/LoginView';
import { homeFor } from '../../shared/session/roleRoutes';
import { SessionGate } from '../../shared/session/SessionGate';
import { useSession } from '../../shared/session/SessionProvider';

/** Sign-in entry point. A signed-in user is sent to the workspace of their role. */
export default function SignIn() {
  const router = useRouter();
  const { authStatus, sessionError, retry, currentUser, login, registerCustomer, logout, changePassword } = useSession();
  const destination = authStatus === 'authenticated' && !currentUser?.must_change_password ? homeFor(currentUser?.role) : null;

  useEffect(() => {
    if (destination) router.replace(destination);
  }, [destination, router]);

  if (authStatus === 'anonymous') {
    return <LoginView onLogin={async (...args) => { await login(...args); }} onRegisterCustomer={async (...args) => { await registerCustomer(...args); }} />;
  }
  if (authStatus === 'authenticated' && currentUser?.must_change_password) {
    return <ChangePasswordView username={currentUser.username} onChangePassword={changePassword} onLogout={logout} />;
  }
  return <SessionGate status={authStatus === 'unavailable' ? 'unavailable' : 'checking'} error={sessionError} onRetry={retry} />;
}
