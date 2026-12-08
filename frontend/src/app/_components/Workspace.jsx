'use client';

import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react';
import { Header } from '../../components/layout/Header';
import { NotificationBell, NotificationDrawer } from '../../components/layout/NotificationDrawer';
import { liveClient } from '../../realtime/client';
import { useLiveEvent } from '../../realtime/useLiveEvent';
import { useNotifications } from '../../realtime/useNotifications';
import { LoginView } from '../../components/auth/LoginView';
import { ChangePasswordView } from '../../components/auth/ChangePasswordView';

import { authApi } from '../../api/authApi';
import { SESSION_REJECTED_EVENT } from '../../api/client';
import { practiceApi } from '../../api/practiceApi';
import { salesCopilotApi } from '../../api/salesCopilotApi';
import { notifyAgendaChange } from '../../components/copilot/agenda/agendaResource';

const CustomerPortalChat = lazy(() => import('../../components/public/CustomerPortalChat').then(module => ({ default: module.CustomerPortalChat })));
const CopilotView = lazy(() => import('../../components/copilot/CopilotView').then(module => ({ default: module.CopilotView })));
const RoleplayView = lazy(() => import('../../components/roleplay/RoleplayView').then(module => ({ default: module.RoleplayView })));
const KnowledgeView = lazy(() => import('../../components/knowledge/KnowledgeView').then(module => ({ default: module.KnowledgeView })));
const ManagerReviewView = lazy(() => import('../../components/manager/ManagerReviewView').then(module => ({ default: module.ManagerReviewView })));
const ShowroomWorkspace = lazy(() => import('../../components/manager/ShowroomWorkspace'));
const ProfileView = lazy(() => import('../../components/profile/ProfileView').then(module => ({ default: module.ProfileView })));
const PublicTestDrivePortal = lazy(() => import('../../components/public/PublicTestDrivePortal').then(module => ({ default: module.PublicTestDrivePortal })));
const loadingWorkspace = <p role="status" className="workspace-loading">Đang tải không gian làm việc…</p>;

function formatScenarios(list) {
  return (list || []).map((scenario) => {
    const model = scenario.title.match(/VF\s*[3-9]/i)?.[0].replace(/\s+/, ' ') || 'VinFast';
    return {
      ...scenario,
      model,
      model_badge: model,
      difficulty: { Easy: 'Cơ bản', Medium: 'Tiêu chuẩn', Hard: 'Nâng cao' }[scenario.difficulty] || scenario.difficulty,
    };
  });
}

export default function Workspace() {
  const [currentUser, setCurrentUser] = useState(null);
  const [authStatus, setAuthStatus] = useState('checking');
  const [sessionError, setSessionError] = useState('');
  const [sessionRetry, setSessionRetry] = useState(0);
  const [currentTab, setCurrentTab] = useState('copilot');
  const [copilotStartPage, setCopilotStartPage] = useState('home');
  const [copilotNavigation, setCopilotNavigation] = useState(0);
  const [scenarios, setScenarios] = useState([]);
  const [scenarioStatus, setScenarioStatus] = useState('loading');
  const [scenarioReloadToken, setScenarioReloadToken] = useState(0);
  const [sourceDocumentId, setSourceDocumentId] = useState(null);
  const [sourceReference, setSourceReference] = useState(null);
  const [knowledgeTab, setKnowledgeTab] = useState('vehicles');
  const [testDriveModel, setTestDriveModel] = useState(undefined);
  const [isNotifOpen, setIsNotifOpen] = useState(false);
  const [busyPresence, setBusyPresence] = useState(false);
  const [copilotQuery, setCopilotQuery] = useState('');
  const [copilotOpened, setCopilotOpened] = useState(true);
  const [crmTarget, setCrmTarget] = useState(null);
  const [customerTarget, setCustomerTarget] = useState(null);
  const [managerTarget, setManagerTarget] = useState(null);
  const [practiceTarget, setPracticeTarget] = useState(null);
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
        setCurrentTab(session.user.role === 'manager' ? 'manager' : 'copilot');
        setCopilotOpened(session.user.role === 'advisor');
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
  const role = currentUser?.role;
  const liveOwner = authStatus === 'authenticated' && !currentUser?.must_change_password ? ownerId : null;
  const notifications = useNotifications(liveOwner, isNotifOpen);

  useEffect(() => {
    if (!liveOwner) return undefined;
    liveClient.start(liveOwner);
    return () => liveClient.stop();
  }, [liveOwner]);

  useEffect(() => {
    if (liveOwner && role === 'advisor') {
      liveClient.setActivity(busyPresence ? 'busy' : currentTab === 'copilot' && copilotStartPage === 'customers' ? 'conversation' : 'available');
    }
  }, [liveOwner, role, currentTab, copilotStartPage, busyPresence]);

  useEffect(() => {
    if (!liveOwner || role !== 'advisor') return;
    const controller = new AbortController();
    async function loadScenarios() {
      try {
        const list = await practiceApi.getScenarios({ signal: controller.signal });
        if (!controller.signal.aborted) {
          setScenarios(formatScenarios(list));
          setScenarioStatus('ready');
        }
      } catch {
        if (!controller.signal.aborted) setScenarioStatus('error');
      }
    }
    void loadScenarios();
    return () => controller.abort();
  }, [liveOwner, role, scenarioReloadToken]);

  const handleLogin = async (username, password, rememberMe) => {
    const user = await authApi.login(username, password, rememberMe);
    setCurrentUser(user);
    setAuthStatus('authenticated');
    notifyAgendaChange();
    setScenarioReloadToken((v) => v + 1);
    if (user.role === 'advisor') {
      setCurrentTab('copilot');
      setCopilotOpened(true);
    } else {
      setCurrentTab(user.role === 'manager' ? 'manager' : 'portal');
    }
  };


  const clearSession = useCallback(() => {
    setCurrentUser(null);
    setAuthStatus('anonymous');
    setCurrentTab('copilot');
    setCopilotStartPage('home');
    setScenarios([]);
    setScenarioStatus('loading');
    setCopilotOpened(false);
    setCopilotQuery('');
    setCrmTarget(null);
    setCustomerTarget(null);
    setManagerTarget(null);
    setPracticeTarget(null);
    setBusyPresence(false);
    setSourceDocumentId(null);
    setSourceReference(null);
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
    if (event_type === 'live.identity_changed') {
      checkSessionAgain();
    }
  });

  const handleLogout = async () => {
    await authApi.logout();
    clearSession();
  };

  const handleUpdateProfile = async (updated) => {
    const newName = (updated?.name || updated?.display_name)?.trim();
    if (newName && newName !== currentUser?.display_name) {
      const savedUser = await authApi.updateProfile(newName);
      setCurrentUser(savedUser);
    }
  };

  const handleChangePassword = async (currentPassword, newPassword) => {
    await authApi.changePassword(currentPassword, newPassword);
    clearSession();
  };

  const handleSelectNotification = async (item) => {
    if (!item.read_at && !await notifications.mark(item.id)) return;
    setIsNotifOpen(false);
    const conversationId = item.payload?.conversation_id;
    if (role === 'customer') {
      setCustomerTarget({ conversationId, appointments: item.notification_type === 'appointment', appointmentId: item.payload?.task_id });
    } else if (role === 'manager') {
      setManagerTarget({ page: item.notification_type === 'assignment' ? 'assignments' : 'reports' });
    } else if (conversationId) {
      setCrmTarget({ conversationId, nonce: Date.now() });
      setCopilotStartPage('customers');
      setCopilotOpened(true);
      setCurrentTab('copilot');
    } else if (['assignment', 'roleplay_result'].includes(item.notification_type)) {
      setPracticeTarget({ sessionId: item.payload?.session_id });
      setCurrentTab('roleplay');
    } else if (item.notification_type === 'appointment') {
      setCrmTarget(null);
      setCopilotStartPage('calendar');
      setCopilotNavigation((value) => value + 1);
      setCurrentTab('copilot');
    }
  };

  const drawer = <NotificationDrawer
    isOpen={isNotifOpen} onClose={() => setIsNotifOpen(false)} notifications={notifications.items}
    count={notifications.count} more={notifications.more} error={notifications.error}
    unreadOnly={notifications.unreadOnly} onFilter={notifications.setUnreadOnly} onRetry={notifications.reload}
    onMore={notifications.next} onMarkAllRead={() => notifications.mark()} onSelectNotification={handleSelectNotification}
    onMarkUnread={id => notifications.mark(id, false)}
    onDismiss={notifications.dismiss}
  />;

  if (authStatus === 'checking' || authStatus === 'unavailable') {
    return (
      <main className="session-gate" aria-labelledby="session-heading">
        <div>
          <h1 id="session-heading">VinFast AI Sales</h1>
          {authStatus === 'checking' ? <p role="status">Đang kiểm tra phiên đăng nhập…</p> : (
            <>
              <p role="alert">{sessionError}</p>
              <button type="button" className="login-submit" onClick={() => {
                setAuthStatus('checking');
                setSessionRetry((value) => value + 1);
              }}>Thử lại</button>
            </>
          )}
        </div>
      </main>
    );
  }

  if (authStatus === 'anonymous') {
    return <LoginView onLogin={handleLogin} onRegisterCustomer={async (username, displayName, password) => {
      await authApi.registerCustomer(username, displayName, password);
      await handleLogin(username, password, false);
    }} />;
  }

  if (currentUser?.must_change_password) {
    return (
      <ChangePasswordView
        username={currentUser.username}
        onChangePassword={handleChangePassword}
        onLogout={handleLogout}
      />
    );
  }

  const notificationButton = <NotificationBell count={notifications.count} onOpen={() => setIsNotifOpen(true)} />;

  if (role === 'showroom_manager') {
    return <Suspense fallback={loadingWorkspace}>
      <ShowroomWorkspace currentUser={currentUser} onLogout={handleLogout} notificationButton={notificationButton} />
      {drawer}
    </Suspense>;
  }

  if (role === 'manager') {
    return <>
      <Suspense fallback={loadingWorkspace}>
        <ManagerReviewView currentUser={currentUser} onLogout={handleLogout} notificationButton={notificationButton} target={managerTarget} />
      </Suspense>
      {drawer}
    </>;
  }

  if (role === 'customer') {
    return <>
      <Suspense fallback={loadingWorkspace}>
        <CustomerPortalChat key={ownerId} currentUser={currentUser} onLogout={handleLogout}
          onUpdateProfile={handleUpdateProfile} onChangePassword={handleChangePassword}
          notificationButton={notificationButton} target={customerTarget} />
      </Suspense>
      {drawer}
    </>;
  }

  const advisorProfile = {
    name: currentUser.display_name,
    username: currentUser.username,
    role: 'Tư vấn viên',
  };

  return (
    <div className={`app-container${currentTab === 'copilot' ? ' copilot-app-container' : ''}${currentTab === 'knowledge' ? ' knowledge-app-container' : ''}${currentTab === 'roleplay' ? ' roleplay-app-container' : ''}`}>
      {/* GLOBAL TOP HEADER */}
      <Header
        currentTab={currentTab}
        onTabChange={(tab) => {
          if (tab === 'home') {
            setCurrentTab('copilot');
            setCrmTarget(null);
            setCopilotStartPage('home');
            setCopilotNavigation((value) => value + 1);
            setCopilotOpened(true);
            return;
          }
          setCurrentTab(tab);
          if (tab === 'portal') setTestDriveModel(undefined);
          if (tab === 'knowledge') setKnowledgeTab('vehicles');
          if (tab === 'copilot') {
            setCrmTarget(null);
            setCopilotStartPage('dashboard');
            setCopilotNavigation((value) => value + 1);
            setCopilotOpened(true);
          }
          window.scrollTo({ top: 0, behavior: 'smooth' });
        }}
        unreadCount={notifications.count}
        onOpenNotifications={() => setIsNotifOpen(true)}
        advisorProfile={advisorProfile}
        onLogout={handleLogout}
        homeActive={currentTab === 'copilot' && copilotStartPage === 'home'}
      />

      {/* MAIN CONTENT AREA */}
      <main className={`main-content${currentTab === 'copilot' ? ' copilot-main-content' : ''}${currentTab === 'knowledge' ? ' knowledge-main-content' : ''}`}>
        <Suspense fallback={loadingWorkspace}>
        {(currentTab === 'copilot' || copilotOpened) && (
          <div style={{ display: currentTab === 'copilot' ? 'flex' : 'none', flex: 1, minHeight: 0, height: '100%', flexDirection: 'column' }}>
            <CopilotView
              currentUser={currentUser}
              initialQuery={copilotQuery}
              crmTarget={crmTarget}
              navigationKey={copilotNavigation}
              startPage={copilotStartPage}
              onNavigatePage={setCopilotStartPage}
              onOpenRoleplay={() => setCurrentTab('roleplay')}
              onBookTestDrive={(model) => {
                setTestDriveModel(model);
                setCurrentTab('portal');
                window.scrollTo(0, 0);
              }}
              onOpenPricing={() => {
                setSourceDocumentId(null);
                setSourceReference(null);
                setKnowledgeTab('fees');
                setCurrentTab('knowledge');
                window.scrollTo(0, 0);
              }}
              onOpenDocument={(documentId, reference = null) => {
                setSourceDocumentId(documentId);
                setSourceReference(reference);
                setKnowledgeTab('vehicles');
                setCurrentTab('knowledge');
              }}
            />
          </div>
        )}

        {currentTab === 'roleplay' && (
          <RoleplayView
            target={practiceTarget}
            onOpenKnowledge={() => {
              setSourceDocumentId(null);
              setSourceReference(null);
              setKnowledgeTab('vehicles');
              setCurrentTab('knowledge');
            }}
            scenarios={scenarios}
            scenarioStatus={scenarioStatus}
            onRetryScenarios={() => {
              setScenarioStatus('loading');
              setScenarioReloadToken((value) => value + 1);
            }}
          />
        )}

        {currentTab === 'knowledge' && (
          <KnowledgeView
            initialTab={knowledgeTab}
            sourceDocumentId={sourceDocumentId}
            sourceReference={sourceReference}
          />
        )}

        {currentTab === 'portal' && (
          <PublicTestDrivePortal
            initialModel={testDriveModel}
            onBack={() => setCurrentTab('copilot')}
            onOpenLeadInCrm={async (conversationId) => {
              await salesCopilotApi.getConversationDetails(conversationId);
              setCrmTarget({ conversationId, nonce: Date.now() });
              setCopilotStartPage('customers');
              setCurrentTab('copilot');
              setCopilotOpened(true);
            }}
          />
        )}

        {currentTab === 'profile' && (
          <ProfileView
            key={currentUser.user_id}
            currentUser={currentUser}
            onUpdateProfile={handleUpdateProfile}
            busyPresence={busyPresence}
            onToggleBusy={() => setBusyPresence((value) => !value)}
            onChangePassword={handleChangePassword}
            onOpenRoleplay={() => setCurrentTab('roleplay')}
          />
        )}
        </Suspense>
      </main>

      {drawer}
    </div>
  );
}
