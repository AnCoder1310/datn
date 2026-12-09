'use client';

import { lazy, Suspense } from 'react';
import { useNotificationCenter } from '../../../shared/session/NotificationCenter';
import { useSession } from '../../../shared/session/SessionProvider';

const ShowroomWorkspace = lazy(() => import('./ShowroomWorkspace'));
const loadingWorkspace = <p role="status" className="workspace-loading">Đang tải không gian làm việc…</p>;

/** Scoped-admin (showroom manager) area, limited by the backend to the showrooms this manager runs. */
export default function ShowroomManagerWorkspace() {
  const { currentUser, logout } = useSession();
  const notificationCenter = useNotificationCenter();
  return <Suspense fallback={loadingWorkspace}>
    <ShowroomWorkspace currentUser={currentUser} onLogout={logout} notificationButton={notificationCenter.button} />
    {notificationCenter.drawer}
  </Suspense>;
}
