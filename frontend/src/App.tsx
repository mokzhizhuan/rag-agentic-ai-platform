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
import { parseRbac, permitsPage, type RbacProfile } from './services/rbacCandidate';
import { useAuthenticators } from './features/account/useAuthenticators';
import { AccountPage } from './features/account/AccountPage';
import { AuthenticatorPrompt } from './features/account/AuthenticatorPrompt';
import { OverviewPage } from './features/overview/OverviewPage';
import './features/overview/overview.css';
import './features/chat/conversationOrganization.css';

const navigation = [
  { label: 'Workspace', items: [['overview', 'Home', 'grid'], ['chat', 'AI Assistant', 'chat'], ['documents', 'Knowledge Library', 'document'], ['create', 'Create Studio', 'create'], ['workflows', 'Automation', 'workflow']] },
  { label: 'AI Engineering', items: [['retrieval', 'Retrieval Lab', 'search'], ['evaluation', 'Evaluation', 'check'], ['benchmarks', 'Benchmarks', 'chart']] },
  { label: 'Operations', items: [['observability', 'Observability', 'activity'], ['diagnostics', 'Diagnostics', 'server'], ['integration', 'Integrations', 'link']] },
] as const;
type Page = typeof navigation[number]['items'][number][0];
const paths: Record<string, string> = {
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  chat: 'M3 4h18v12H8l-5 4z', document: 'M6 3h9l4 4v14H6z M14 3v5h5 M9 12h7 M9 16h7',
  create: 'M12 3v18 M3 12h18 M5 5l14 14 M19 5L5 19', workflow: 'M3 4h7v5H3z M14 15h7v5h-7z M7 9v8h7 M17 15V6h-7',
  search: 'M16 16l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0', check: 'M4 4h16v16H4z M8 12l3 3 5-6',
  chart: 'M4 20V4 M4 20h16 M8 16v-5 M13 16V7 M18 16V4', activity: 'M2 12h5l3-8 4 16 3-8h5',
  server: 'M3 4h18v6H3z M3 14h18v6H3z M6 7h1 M6 17h1', link: 'M9 15l6-6 M8 17l-2 2a3.5 3.5 0 0 1-5-5l5-5a3.5 3.5 0 0 1 5 0 M16 7l2-2a3.5 3.5 0 0 1 5 5l-5 5a3.5 3.5 0 0 1-5 0',
};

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
  if (!profile) return <main><h1>{ragText(workspaceName)}</h1><p role="status">{failed?ragText("Unable to load account permissions."):ragText('Loading account permissions…')}</p>{failed && <button onClick={()=>setRetry(v=>v+1)}>{ragText("Retry")}</button>}<button onClick={()=>keycloak.logout({redirectUri:window.location.origin + '/'})}>{ragText("Sign out")}</button></main>;
  return <AuthorizedWorkspace keycloak={keycloak} profile={profile}/>;
}

function AuthorizedWorkspace({keycloak,profile}: {keycloak: Keycloak; profile:RbacProfile}) {
  const workspace = useWorkspace(keycloak,profile);
  const canPage = (page: Page) => permitsPage(profile,page);
  const { tab, setTab, error, notice, setError, setNotice } = workspace;
  const [overview, setOverview] = useState(true);
  const [menuOpen, setMenuOpen] = useState(false);
  const [engineering, setEngineering] = useState(false);
  const [navCollapsed, setNavCollapsed] = useState(() => {
    try { return window.localStorage.getItem('rag.ui.navCollapsed') === '1'; } catch { return false; }
  });
  useEffect(() => { try { window.localStorage.setItem('rag.ui.navCollapsed', navCollapsed ? '1' : '0'); } catch { /* optional preference */ } }, [navCollapsed]);
  const active = overview ? 'overview' : tab;
  const navigate = (page: Page) => {
    if (!canPage(page)) return;
    if (page === 'overview') { setTab('chat'); setOverview(true); }
    else { setTab(page); setOverview(false); }
    if (navigation.slice(1).some(group => group.items.some(([id]) => id === page))) setEngineering(true);
    setMenuOpen(false);
  };
  return (
    <main className={`rag-shell rag-dashboard-shell rag-unified-shell${navCollapsed ? ' rag-nav-collapsed' : ''}`}>
      <header>
        <div className="rag-brand"><h1>{ragText(workspaceName)}</h1><span>{ragText("Knowledge & AI automation")}</span></div>
        <div className="action rag-account">
          <button type="button" className="rag-menu-toggle" aria-expanded={menuOpen} aria-controls="workspace-navigation" onClick={() => setMenuOpen(v => !v)}>{menuOpen ? ragText('Close menu') : ragText('Menu')}</button>
          <LanguageMenu />
          <details className="rag-account-menu"><summary aria-label={ragText("Account menu")}><span className="rag-avatar" aria-hidden="true">{String(keycloak.tokenParsed?.preferred_username || 'U').slice(0, 1).toUpperCase()}</span><span className="rag-account-name">{keycloak.tokenParsed?.preferred_username || 'Account'}</span><span aria-hidden="true">⌄</span></summary><div className="rag-account-popover"><small>{ragText("Signed in as")}</small><strong>{keycloak.tokenParsed?.preferred_username || 'Account'}</strong><small>{profile.roles.join(', ') || 'No application roles'}</small><small>{profile.mode === 'shadow' ? ragText("RBAC policy preview — enforcement pending") : ragText("Isolated permission test")}</small><button type="button" onClick={() => window.location.assign('/account')}>{ragText("Account")}</button><button type="button" className="rag-logout" onClick={() => keycloak.logout({ redirectUri: window.location.origin + '/' })}>{ragText("Sign out")}</button></div></details>
        </div>
      </header>
      <nav id="workspace-navigation" aria-label={ragText("Workspace navigation")} className={`tabs rag-navigation${menuOpen ? ' rag-navigation-open' : ''}`}>
        <div className="rag-nav-top"><span>{ragText("Workspace")}</span><button type="button" className="rag-nav-collapse" title={navCollapsed ? ragText('Expand navigation') : ragText('Collapse navigation')} aria-label={navCollapsed ? ragText('Expand navigation') : ragText('Collapse navigation')} aria-expanded={!navCollapsed} onClick={() => setNavCollapsed(v => !v)}><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"><rect x="3" y="4" width="18" height="16" rx="2"/><path d={navCollapsed ? "M9 4v16m4-7 3-3-3-3" : "M9 4v16m7-7-3-3 3-3"}/></svg></button></div>
        <div className="rag-nav-group rag-main-nav">
          {navigation[0].items.filter(([id])=>canPage(id)).map(([id, label, icon]) => <button key={id} type="button" title={ragText(label)} aria-label={ragText(label)} aria-current={active === id ? 'page' : undefined} className={active === id ? 'selected' : ''} onClick={() => navigate(id)}>
            <svg aria-hidden="true" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={paths[icon]}/></svg><span>{ragText(label)}</span>
          </button>)}
        </div>
        {navigation.slice(1).some(group=>group.items.some(([id])=>canPage(id))) && <button type="button" className="rag-engineering-toggle" title={ragText("Engineering tools")} aria-label={ragText("Engineering tools")} aria-expanded={engineering} aria-controls="rag-engineering-group" onClick={() => setEngineering(v => !v)}><svg aria-hidden="true" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"><path d="M4 6h16M4 12h16M4 18h16M8 3v6m8 0v6m-6 0v6"/></svg><span>{ragText("Engineering tools")}</span><i aria-hidden="true">{engineering ? '⌄' : '›'}</i></button>}
        <div id="rag-engineering-group" hidden={!engineering}>
          {navigation.slice(1).filter(group=>group.items.some(([id])=>canPage(id))).map(group => <div className="rag-nav-group" key={group.label}>
            <p className="rag-nav-heading">{ragText(group.label)}</p>
            {group.items.filter(([id])=>canPage(id)).map(([id, label, icon]) => <button key={id} type="button" title={ragText(label)} aria-label={ragText(label)} aria-current={active === id ? 'page' : undefined} className={active === id ? 'selected' : ''} onClick={() => navigate(id)}>
              <svg aria-hidden="true" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={paths[icon]}/></svg><span>{ragText(label)}</span>
            </button>)}
          </div>)}
        </div>
        <div className="rag-nav-foot" title={ragText("Private workspace")}><svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"><path d="M12 3 4 6v6c0 5 8 9 8 9s8-4 8-9V6z M8 12l3 3 5-6"/></svg><span>{ragText("Private workspace")}</span></div>
      </nav>
      <div className="rag-page-messages">
        {!overview && error && <div className="error" role="alert">{error} <button type="button" onClick={() => setError('')}>{ragText("Dismiss error")}</button></div>}
        {!overview && notice && <div className="notice" role="status">{notice} <button type="button" onClick={() => setNotice('')}>{ragText("Dismiss notice")}</button></div>}
      </div>
      {(overview || !canPage(tab)) ? <OverviewPage api={workspace.api} navigate={navigate} profile={profile} />
      : tab === 'chat' ? <ChatPage workspace={workspace} />
      : tab === 'create' ? <ArtifactsPage workspace={workspace} />
      : tab === 'benchmarks' ? <BenchmarkPage keycloak={keycloak} />
      : tab === 'retrieval' ? <RetrievalLab workspace={workspace} />
      : tab === 'observability' ? <ObservabilityPage keycloak={keycloak} />
      : tab === 'evaluation' ? <EvaluationPage keycloak={keycloak} />
      : tab === 'workflows' ? <WorkflowPage keycloak={keycloak} />
      : tab === 'integration' ? <IntegrationPage keycloak={keycloak} />
      : tab === 'diagnostics' ? <DiagnosticsPage workspace={workspace} />
      : <KnowledgePage workspace={workspace} />}
      <p data-rag-footer="true" className="muted">{ragText(workspaceName)} · {ragText("Your knowledge, conversations and automation")}</p>
    </main>
  );
}
