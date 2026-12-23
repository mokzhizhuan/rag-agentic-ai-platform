import { ragText } from './../../ragLanguage';
import { SystemReadinessPanel } from './SystemReadinessPanel';
import type { Workspace } from '../../hooks/useWorkspace';
export function DiagnosticsPage({ workspace }: {
    workspace: Workspace;
}) {
    const { 
        artifacts, 
        docs, 
        generationJobs, 
        mode, 
        provider, 
        refresh, 
        refreshArtifacts, 
        refreshGenerationJobs, 
        removeAllFailedGenerationJobs, 
        removeFailedGenerationJob, 
        setError 
    } = workspace;
    return (<section className="diagnostics-studio">
      <h2>{ragText("System health")}</h2>
      <p className="diagnostics-intro">Account activity and artifact-generation status from existing API responses. The separate readiness check below is manual and does not execute generated code.</p>
      <SystemReadinessPanel api={workspace.api}/>
      <div className="diagnostics-actions">
          <button type="button" onClick={() => { void Promise.all([refresh(), refreshArtifacts(), refreshGenerationJobs()]).catch(e => setError(String(e))); }}>{ragText("Refresh diagnostics")}</button>
          <span className="diagnostics-intro">Displayed data is a snapshot of the latest successful requests.</span>
        </div>
      <div className="diagnostics-grid">
        <div className="diagnostics-stat">
            <span>Knowledge documents</span>
            <strong>{docs.length}</strong>
          </div>
        <div className="diagnostics-stat">
            <span>Generated artifacts</span>
            <strong>{artifacts.length}</strong>
          </div>
        <div className="diagnostics-stat">
            <span>Running / queued jobs</span>
            <strong>{generationJobs.filter(j => j.status === 'running' || j.status === 'queued').length}</strong>
          </div>
        <div className="diagnostics-stat">
            <span>Failed jobs in loaded history</span>
            <strong>{generationJobs.filter(j => j.status === 'failed').length}</strong>
          </div>
      </div>
      <article className="rag-job-chart"><h3>Generation jobs by status</h3><p className="muted">Loaded history only · {generationJobs.length} records</p>
        {generationJobs.length ? Array.from(new Set(generationJobs.map(j => j.status))).sort().map(status => {
          const count = generationJobs.filter(j => j.status === status).length;
          return <div className="rag-chart-row" key={status}><span>{status}</span><progress aria-label={`${status}: ${count} jobs`} value={count} max={generationJobs.length}/><strong>{count}</strong></div>;
        }) : <p className="muted">No jobs returned.</p>}
      </article>
      <div className="diagnostics-cards">
        <article className="diagnostics-card">
            <div className="failed-cleanup-toolbar">
              <h3>Generation activity</h3>
              {generationJobs.some(j => j.status === 'failed') && <button type="button" className="failed-cleanup-all" onClick={() => void removeAllFailedGenerationJobs('diagnostics')}>Remove All Failed Jobs</button>}
            </div>
            <ul>{generationJobs.length === 0 ? <li>No generation jobs returned.</li> : generationJobs.slice(0, 10).map(j => <li key={j.id}>
                <span className="diagnostics-tag">#{j.id} · {j.status}</span> {j.title || 'Generated artifact'} · {j.stage || 'No stage reported'} · {j.percent ?? 0}%{j.error && <p>Reported error: {j.error}</p>}
                {j.status === 'failed' && <button type="button" className="failed-cleanup-one" onClick={() => void removeFailedGenerationJob(j.id, 'diagnostics')} aria-label={`Remove failed job ${j.id}`}>{ragText("Remove")}</button>}
              </li>)}</ul>
          </article>
        <article className="diagnostics-card">
            <h3>Current workspace settings</h3>
            <ul>
              <li>Selected AI provider: <strong>{provider === 'openai' ? 'OpenAI' : 'Ollama'}</strong> (selection only; connectivity not tested)</li>
              <li>Chat routing mode: <strong>{mode}</strong> (selection only)</li>
              <li>Knowledge documents indexed/ready: <strong>{docs.filter(d => d.status === 'ready').length}</strong> {ragText("of")} {docs.length}
              </li>
              <li>Available ZIP artifacts: <strong>{artifacts.filter(a => a.format === 'zip' || a.filename.toLowerCase().endsWith('.zip')).length}</strong>
              </li>
              <li>Most recent job: <strong>{generationJobs.length ? `#${generationJobs[0].id} (${generationJobs[0].status})` : 'None reported'}</strong>
              </li>
            </ul>
          </article>
      </div>
      <div className="diagnostics-note">
          <strong>Scope of diagnostics:</strong> Counts describe records returned for the signed-in account; the jobs API may return a limited history. These account counts are not a real-time health monitor. Use the separate readiness snapshot for limited service connectivity checks. Model inference, worker health and retrieval quality require the documented acceptance tests. No simulated metrics are shown.</div>
    </section>);
}
