import './phase8-failed-cleanup.css';
import './phase8-diagnostics.css';
import './phase8-shell.css';
import './phase8-studios.css';
import './phase8-agentic.css';
import './phase10-frameworks.css';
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

export default function App({ keycloak }: { keycloak: Keycloak }) {
  const workspace = useWorkspace(keycloak);
  const { tab, setTab, docs, error, notice, setError, setNotice } = workspace;

  return (
    <main className="rag-shell">
      <header>
        <h1>RAG Knowledge AI</h1>
        <div className="action">
          <span className="muted">{keycloak.tokenParsed?.preferred_username}</span>
          <button onClick={() => keycloak.logout({ redirectUri: 'http://localhost:5174/' })}>
            Logout
          </button>
        </div>
      </header>

      <nav className="tabs">
        <button className={tab === 'chat' ? 'selected' : ''} onClick={() => setTab('chat')}>
          AI Chat
        </button>
        <button className={tab === 'documents' ? 'selected' : ''} onClick={() => setTab('documents')}>
          Knowledge Base ({docs.length})
        </button>
        <button className={tab === 'create' ? 'selected' : ''} onClick={() => setTab('create')}>
          Create Files
        </button>
        <button className={tab === 'diagnostics' ? 'selected' : ''} onClick={() => setTab('diagnostics')}>
          Diagnostics
        </button>
        <button
            className={tab === 'benchmarks' ? 'selected' : ''}
            onClick={() => setTab('benchmarks')}
        >
            AI Benchmarks
        </button>
        <button className={tab === 'retrieval' ? 'selected' : ''} onClick={() => setTab('retrieval')}>AI Retrieval Lab</button>
        <button className={tab === 'observability' ? 'selected' : ''} onClick={() => setTab('observability')}>AI Observability</button>
        <button
            className={
                tab === 'evaluation'
                    ? 'selected'
                    : ''
            }
            onClick={() => setTab('evaluation')}
        >
            AI Evaluation
        </button>
        <button className={tab === 'workflows' ? 'selected' : ''} onClick={() => setTab('workflows')}>AI Workflows</button>
        <button className={tab === 'integration' ? 'selected' : ''} onClick={() => setTab('integration')}>AI Integration</button>
      </nav>

      {error && <div className="error" role="alert">{error} <button type="button" onClick={() => setError('')}>Dismiss error</button></div>}
      {notice && <div className="notice" role="status">{notice} <button type="button" onClick={() => setNotice('')}>Dismiss notice</button></div>}

      {tab === 'chat' ? <ChatPage workspace={workspace} />
      : tab === 'create' ? <ArtifactsPage workspace={workspace} />
      : tab === 'benchmarks' ? <BenchmarkPage keycloak={keycloak} />
      : tab === 'retrieval' ? <RetrievalLab workspace={workspace} />
      : tab === 'observability' ? <ObservabilityPage keycloak={keycloak} />
      : tab === 'evaluation' ? <EvaluationPage keycloak={keycloak} />
      : tab === 'workflows' ? <WorkflowPage keycloak={keycloak} />
      : tab === 'integration' ? <IntegrationPage keycloak={keycloak} />
      : tab === 'diagnostics' ? <DiagnosticsPage workspace={workspace} />
      : <KnowledgePage workspace={workspace} />}

      <p className="muted">Local development · Keycloak-secured · RAG sources from your uploaded documents</p>
    </main>
  );
}
