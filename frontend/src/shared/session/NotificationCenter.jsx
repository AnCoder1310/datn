'use client';

import { NotificationBell, NotificationDrawer } from '../components/layout/NotificationDrawer';
import { useSession } from './SessionProvider';

/**
 * Notification bell and drawer for the signed-in user. Marking as read is shared; what happens when a
 * notification is opened belongs to the role workspace, which passes `onOpen`.
 */
export function useNotificationCenter(onOpen) {
  const { notifications, isNotifOpen, setIsNotifOpen } = useSession();

  const handleSelect = async (item) => {
    if (!item.read_at && !await notifications.mark(item.id)) return;
    setIsNotifOpen(false);
    onOpen?.(item);
  };

  const button = <NotificationBell count={notifications.count} onOpen={() => setIsNotifOpen(true)} />;
  const drawer = <NotificationDrawer
    isOpen={isNotifOpen} onClose={() => setIsNotifOpen(false)} notifications={notifications.items}
    count={notifications.count} more={notifications.more} error={notifications.error}
    unreadOnly={notifications.unreadOnly} onFilter={notifications.setUnreadOnly} onRetry={notifications.reload}
    onMore={notifications.next} onMarkAllRead={() => notifications.mark()} onSelectNotification={handleSelect}
    onMarkUnread={id => notifications.mark(id, false)}
    onDismiss={notifications.dismiss}
  />;
  return { button, drawer, count: notifications.count, open: () => setIsNotifOpen(true) };
}
