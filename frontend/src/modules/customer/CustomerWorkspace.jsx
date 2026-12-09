'use client';

import { lazy, Suspense, useState } from 'react';
import { useNotificationCenter } from '../../shared/session/NotificationCenter';
import { useSession } from '../../shared/session/SessionProvider';

const CustomerPortalChat = lazy(() => import('./components/CustomerPortalChat').then(module => ({ default: module.CustomerPortalChat })));
const loadingWorkspace = <p role="status" className="workspace-loading">Đang tải không gian làm việc…</p>;

/** Customer area: the signed-in Customer Portal (vehicles, showrooms, booking, account, chat). */
export default function CustomerWorkspace() {
  const { currentUser, logout, updateProfile, changePassword } = useSession();
  const [customerTarget, setCustomerTarget] = useState(null);
  const notificationCenter = useNotificationCenter((item) => {
    setCustomerTarget({
      conversationId: item.payload?.conversation_id,
      appointments: item.notification_type === 'appointment',
      appointmentId: item.payload?.task_id,
    });
  });
  return <>
    <Suspense fallback={loadingWorkspace}>
      <CustomerPortalChat key={currentUser.user_id} currentUser={currentUser} onLogout={logout}
        onUpdateProfile={updateProfile} onChangePassword={changePassword}
        notificationButton={notificationCenter.button} target={customerTarget} />
    </Suspense>
    {notificationCenter.drawer}
  </>;
}
