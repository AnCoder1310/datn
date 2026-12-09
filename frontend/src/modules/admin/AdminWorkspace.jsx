'use client';

import { lazy, Suspense, useState } from 'react';
import { useNotificationCenter } from '../../shared/session/NotificationCenter';
import { useSession } from '../../shared/session/SessionProvider';

const ManagerReviewView = lazy(() => import('./components/ManagerReviewView').then(module => ({ default: module.ManagerReviewView })));
const loadingWorkspace = <p role="status" className="workspace-loading">Đang tải không gian làm việc…</p>;

/** System-admin (manager) area: dashboard, assignments, reviews, knowledge, showrooms, accounts. */
export default function AdminWorkspace() {
  const { currentUser, logout } = useSession();
  const [managerTarget, setManagerTarget] = useState(null);
  const notificationCenter = useNotificationCenter((item) => {
    setManagerTarget({ page: item.notification_type === 'assignment' ? 'assignments' : 'reports' });
  });
  return <>
    <Suspense fallback={loadingWorkspace}>
      <ManagerReviewView currentUser={currentUser} onLogout={logout} notificationButton={notificationCenter.button} target={managerTarget} />
    </Suspense>
    {notificationCenter.drawer}
  </>;
}
