'use client';

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { authApi } from '../api/authApi';
import { SESSION_REJECTED_EVENT } from '../api/client';
import { notifyAgendaChange } from '../hooks/agendaResource';
import { clearPersonalStorage } from './userStorage';
import { liveClient } from '../realtime/client';
import { useLiveEvent } from '../realtime/useLiveEvent';
import { useNotifications } from '../realtime/useNotifications';

export const SessionContext = createContext(null);

/**
 * Owns the signed-in identity for every role: session restore, login/logout, the live connection
 * and the notification feed. Role workspaces read it with `useSession()`.
 */
export function SessionProvider({ children }) {
  const [currentUser, setCurrentUser] = useState(null);
  const [authStatus, setAuthStatus] = useState('checking');
  const [sessionError, setSessionError] = useState('');
  const [sessionRetry, setSessionRetry] = useState(0);
  const [isNotifOpen, setIsNotifOpen] = useState(false);
  const recoveringSession = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    async function restoreSession() {
      try {
        const session = await authApi.getSession({ signal: controller.signal });
        if (controller.signal.aborted) return;
        if (!session?.authenticated || !session.user) {
          setAuthStatus('anonymous');
          return;
        }
        setCurrentUser(session.user);
        setAuthStatus('authenticated');
      } catch (error) {
        if (!controller.signal.aborted) {
          setSessionError(error.message || 'Không thể kết nối máy chủ.');
          setAuthStatus('unavailable');
        }
      } finally {
        if (!controller.signal.aborted) recoveringSession.current = false;
      }
    }
    void restoreSession();
    return () => controller.abort();
  }, [sessionRetry]);

  const ownerId = currentUser?.user_id;
  const liveOwner = authStatus === 'authenticated' && !currentUser?.must_change_password ? ownerId : null;
  const notifications = useNotifications(liveOwner, isNotifOpen);

  useEffect(() => {
    if (!liveOwner) return undefined;
    liveClient.start(liveOwner);
    return () => liveClient.stop();
  }, [liveOwner]);

  const clearSession = useCallback(() => {
    // Conversation history and drafts of the person who just left must not survive in this browser.
    clearPersonalStorage();
    setCurrentUser(null);
    setAuthStatus('anonymous');
    setIsNotifOpen(false);
    notifyAgendaChange();
  }, []);

  const checkSessionAgain = useCallback(() => {
    if (recoveringSession.current) return;
    recoveringSession.current = true;
    clearSession();
    setAuthStatus('checking');
    setSessionRetry((value) => value + 1);
  }, [clearSession]);

  useEffect(() => {
    if (authStatus !== 'authenticated') return undefined;
    window.addEventListener(SESSION_REJECTED_EVENT, checkSessionAgain);
    return () => window.removeEventListener(SESSION_REJECTED_EVENT, checkSessionAgain);
  }, [authStatus, checkSessionAgain]);

  useLiveEvent(({ event_type }) => {
    if (event_type === 'live.identity_changed') checkSessionAgain();
  });

  const login = useCallback(async (username, password, rememberMe) => {
    const user = await authApi.login(username, password, rememberMe);
    // A previous person may have closed the tab without logging out.
    clearPersonalStorage();
    setCurrentUser(user);
    setAuthStatus('authenticated');
    notifyAgendaChange();
    return user;
  }, []);

  const registerCustomer = useCallback(async (username, displayName, password) => {
    await authApi.registerCustomer(username, displayName, password);
    return login(username, password, false);
  }, [login]);

  const logout = useCallback(async () => {
    await authApi.logout();
    clearSession();
  }, [clearSession]);

  const updateProfile = useCallback(async (updated) => {
    const newName = (updated?.name || updated?.display_name)?.trim();
    if (newName && newName !== currentUser?.display_name) {
      setCurrentUser(await authApi.updateProfile(newName));
    }
  }, [currentUser?.display_name]);

  const changePassword = useCallback(async (currentPassword, newPassword) => {
    await authApi.changePassword(currentPassword, newPassword);
    clearSession();
  }, [clearSession]);

  const retry = useCallback(() => {
    setAuthStatus('checking');
    setSessionRetry((value) => value + 1);
  }, []);

  const value = useMemo(() => ({
    currentUser, role: currentUser?.role, authStatus, sessionError, notifications, isNotifOpen, setIsNotifOpen,
    login, registerCustomer, logout, updateProfile, changePassword, retry,
  }), [currentUser, authStatus, sessionError, notifications, isNotifOpen, login, registerCustomer, logout,
    updateProfile, changePassword, retry]);

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const session = useContext(SessionContext);
  if (!session) throw new Error('useSession must be used inside <SessionProvider>.');
  return session;
}
