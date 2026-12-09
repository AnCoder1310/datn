'use client';

import { lazy, Suspense, useEffect, useState } from 'react';
import { Header } from './layout/Header';
import { practiceApi } from './api/practiceApi';
import { salesCopilotApi } from './api/salesCopilotApi';
import { liveClient } from '../../shared/realtime/client';
import { useNotificationCenter } from '../../shared/session/NotificationCenter';
import { useSession } from '../../shared/session/SessionProvider';

const CopilotView = lazy(() => import('./components/copilot/CopilotView').then(module => ({ default: module.CopilotView })));
const RoleplayView = lazy(() => import('./components/roleplay/RoleplayView').then(module => ({ default: module.RoleplayView })));
const KnowledgeView = lazy(() => import('./components/knowledge/KnowledgeView').then(module => ({ default: module.KnowledgeView })));
const ProfileView = lazy(() => import('./components/profile/ProfileView').then(module => ({ default: module.ProfileView })));
const PublicTestDrivePortal = lazy(() => import('./components/testDrive/PublicTestDrivePortal').then(module => ({ default: module.PublicTestDrivePortal })));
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

/** Advisor area: Copilot/CRM, practice, knowledge, test-drive desk and profile. */
export default function AdvisorWorkspace() {
  const { currentUser, logout, updateProfile, changePassword } = useSession();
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
  const [busyPresence, setBusyPresence] = useState(false);
  const [copilotOpened, setCopilotOpened] = useState(true);
  const [crmTarget, setCrmTarget] = useState(null);
  const [practiceTarget, setPracticeTarget] = useState(null);
  const ownerId = currentUser.user_id;

  useEffect(() => {
    liveClient.setActivity(busyPresence ? 'busy' : currentTab === 'copilot' && copilotStartPage === 'customers' ? 'conversation' : 'available');
  }, [ownerId, currentTab, copilotStartPage, busyPresence]);

  useEffect(() => {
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
  }, [ownerId, scenarioReloadToken]);

  const notificationCenter = useNotificationCenter((item) => {
    const conversationId = item.payload?.conversation_id;
    if (conversationId) {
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
  });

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
        unreadCount={notificationCenter.count}
        onOpenNotifications={notificationCenter.open}
        advisorProfile={advisorProfile}
        onLogout={logout}
        homeActive={currentTab === 'copilot' && copilotStartPage === 'home'}
      />

      {/* MAIN CONTENT AREA */}
      <main className={`main-content${currentTab === 'copilot' ? ' copilot-main-content' : ''}${currentTab === 'knowledge' ? ' knowledge-main-content' : ''}`}>
        <Suspense fallback={loadingWorkspace}>
        {(currentTab === 'copilot' || copilotOpened) && (
          <div style={{ display: currentTab === 'copilot' ? 'flex' : 'none', flex: 1, minHeight: 0, height: '100%', flexDirection: 'column' }}>
            <CopilotView
              currentUser={currentUser}
              initialQuery=""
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
            onUpdateProfile={updateProfile}
            busyPresence={busyPresence}
            onToggleBusy={() => setBusyPresence((value) => !value)}
            onChangePassword={changePassword}
            onOpenRoleplay={() => setCurrentTab('roleplay')}
          />
        )}
        </Suspense>
      </main>

      {notificationCenter.drawer}
    </div>
  );
}
