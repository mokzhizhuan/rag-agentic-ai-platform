import './ragLanguageLayout.css';
import { ragText, useRagLanguage, LanguageMenu } from './ragLanguage';
import { workspaceName } from './workspace';
import './failed-job-cleanup.css';
import './diagnostics.css';
import './shell.css';
import './studios.css';
import './agentic.css';
import './frameworks.css';
import {EvaluationPage,} from './features/evaluation/EvaluationPage';
import { ObservabilityPage } from './features/observability/ObservabilityPage';
import type Keycloak from 'keycloak-js';
import { useWorkspace } from './hooks/useWorkspace';
import { ChatPage } from './features/chat/ChatPage';
import { ArtifactsPage } from './features/artifacts/ArtifactsPage';
import { DiagnosticsPage } from './features/diagnostics/DiagnosticsPage';
import { KnowledgePage } from './features/knowledge/KnowledgePage';
import { BenchmarkPage } from './features/benchmarks/BenchmarkPage';
import { RetrievalLab } from './features/retrieval/RetrievalLab';
import { IntegrationPage } from './features/integration/IntegrationPage';
import { WorkflowPage } from './features/workflows/WorkflowPage';

import { useEffect, useMemo, useState } from 'react';
import { createApi } from './services/api';
import { parseRbac, permits, permitsPage, type RbacProfile } from './services/rbacCandidate';
import { useAuthenticators } from './features/account/useAuthenticators';
import { AccountPage } from './features/account/AccountPage';
import { AuthenticatorPrompt } from './features/account/AuthenticatorPrompt';
import { OverviewPage } from './features/overview/OverviewPage';
import './features/overview/overview.css';
import { navigation } from './features/shell/navigation';
import { AppShell } from './features/shell/AppShell';
import type { Command } from './features/shell/CommandMenu';
import { ModelsPage } from './features/models/ModelsPage';
import { pageFromPath, pathForPage, type Page } from './services/routes';
import './features/chat/conversationOrganization.css';

export default function App({ keycloak }: { keycloak: Keycloak }) {
  useRagLanguage();
  const authenticators = useAuthenticators(keycloak);
  if (window.location.pathname === '/account' || window.location.pathname === '/account/') {
    return <AccountPage keycloak={keycloak} authenticators={authenticators} />;
  }
  return (
    <AuthenticatorPrompt key={keycloak.subject} keycloak={keycloak} authenticators={authenticators}>
      <WorkspaceSession keycloak={keycloak} />
    </AuthenticatorPrompt>
  );
}

function WorkspaceSession({ keycloak }: { keycloak: Keycloak }) {
  const api = useMemo(() => createApi(keycloak), [keycloak]);
  const [profile,setProfile] = useState<RbacProfile | null>(null);
  const [failed,setFailed] = useState(false);
  const [retry,setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController(); setFailed(false);
    void api('/api/auth/me/', {signal:controller.signal}).then(value=>{
      if (!controller.signal.aborted) setProfile(parseRbac(value.rbac));
    }).catch(()=>{if (!controller.signal.aborted) setFailed(true);});
    return ()=>controller.abort();
  },[api,retry]);
  if (!profile) return <main className="app-gate"><h1>{ragText(workspaceName)}</h1><p role="status">{failed?ragText("Your account permissions could not be loaded. Check that the backend is running."):ragText('Loading account permissions…')}</p>{failed && <button type="button" className="primary" onClick={()=>setRetry(v=>v+1)}>{ragText("Retry")}</button>}<button type="button" onClick={()=>keycloak.logout({redirectUri:window.location.origin + '/'})}>{ragText("Sign out")}</button></main>;
  return <AuthorizedWorkspace keycloak={keycloak} profile={profile}/>;
}

function AuthorizedWorkspace({keycloak,profile}: {keycloak: Keycloak; profile:RbacProfile}) {
  const workspace = useWorkspace(keycloak,profile);
  const { api, tab, setTab, error, notice, setError, setNotice, question, busy } = workspace;
  const allowed = (path: string): Page => { const page = pageFromPath(path); return permitsPage(profile,page) ? page : 'overview'; };
  const [page, setPage] = useState<Page>(() => allowed(window.location.pathname));
  const [asking, setAsking] = useState(false);
  // Home and Models keep their own state; the other pages share the workspace tab.
  const scope = page === 'overview' || page === 'models' ? null : page;
  useEffect(() => { setTab(scope ?? 'chat'); }, [scope]);
  useEffect(() => {
    const back = () => setPage(allowed(window.location.pathname));
    window.addEventListener('popstate', back);
    return () => window.removeEventListener('popstate', back);
  }, [profile]);
  useEffect(() => {
    const item = navigation.flatMap(group => group.items).find(entry => entry.page === page);
    document.title = `${item ? ragText(item.label) : ''} | ${workspaceName}`;
  });
  function navigate(next: Page) {
    if (!permitsPage(profile,next)) return;
    if (next !== page) { window.history.pushState(null, '', pathForPage(next)); setPage(next); window.scrollTo(0, 0); }
  }
  function newChat() {
    if (busy) return;
    workspace.setGraphExecution({ route: null, nodes: [], error: '' }); workspace.setActiveId(null); workspace.setMessages([]); workspace.setChatFiles([]);
    workspace.setPendingQuestion(''); workspace.setStreamText(''); workspace.setStreamSources([]);
  }
  function ask(text: string) {
    if (!busy) {
      newChat();
      // Auto mode lets the model decide whether to search, and it can skip the documents.
      if (workspace.docs.length) workspace.setMode('rag');
      workspace.setQuestion(text); setAsking(true);
    }
    navigate('chat');
  }
  function openChat(id: number) { navigate('chat'); void workspace.selectConversation(id); }
  // Sends once the chat page holds the new question.
  useEffect(() => { if (asking && tab === 'chat' && page === 'chat' && question) { setAsking(false); void workspace.send(); } }, [asking, tab, page, question]);

  const commands: Command[] = permitsPage(profile,'chat') ? [
    { id: 'new-chat', label: ragText('New conversation'), group: ragText('Action'), icon: 'M12 5v14 M5 12h14', run: () => { newChat(); navigate('chat'); } },
    ...workspace.conversations.map(chat => ({ id: `chat-${chat.id}`, label: chat.title, group: ragText('Conversation'), icon: 'M4 5h16v11H9l-5 4z', run: () => openChat(chat.id) })),
  ] : [];
  return <AppShell keycloak={keycloak} profile={profile} page={page} navigate={navigate} commands={commands} onRecovered={() => void workspace.refresh()}>
    {scope === tab && error && <div className="app-callout app-callout-error" role="alert"><p>{error}</p><button type="button" onClick={() => setError('')}>{ragText("Dismiss error")}</button></div>}
    {scope === tab && notice && <div className="app-callout" role="status"><p>{notice}</p><button type="button" onClick={() => setNotice('')}>{ragText("Dismiss notice")}</button></div>}
    {profile.mode === 'enforced' && !profile.permissions.length && <div className="app-callout" role="status"><p>{ragText('Your account has no role yet. Ask an administrator for the role rag-user, then sign in again.')}</p></div>}
    {page === 'overview' ? <OverviewPage workspace={workspace} navigate={navigate} profile={profile} onAsk={ask} onOpenChat={openChat} />
    : page === 'models' ? <ModelsPage api={api} />
    : page === 'chat' ? <ChatPage workspace={workspace} />
    : page === 'create' ? <ArtifactsPage workspace={workspace} />
    : page === 'benchmarks' ? <BenchmarkPage keycloak={keycloak} mayCompare={permits(profile, 'engineering')} />
    : page === 'retrieval' ? <RetrievalLab workspace={workspace} />
    : page === 'observability' ? <ObservabilityPage keycloak={keycloak} />
    : page === 'evaluation' ? <EvaluationPage keycloak={keycloak} />
    : page === 'workflows' ? <WorkflowPage keycloak={keycloak} />
    : page === 'integration' ? <IntegrationPage keycloak={keycloak} />
    : page === 'diagnostics' ? <DiagnosticsPage workspace={workspace} />
    : <KnowledgePage workspace={workspace} />}
  </AppShell>;
}
