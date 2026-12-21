import { ragText, ragUpdatedAt } from './../../ragLanguage';
import { useCallback, useEffect, useRef, useState } from 'react';
import type { Api } from '../../services/api';
import { readOverview } from './dashboardData';
import type { OverviewSnapshot, Metric } from './dashboardData';
import { permitsPage, permits, type RbacProfile } from '../../services/rbacCandidate';
import { SystemReadinessPanel } from '../diagnostics/SystemReadinessPanel';

type Destination = 'chat' | 'documents' | 'create' | 'workflows' | 'diagnostics' | 'retrieval' | 'observability';
function Count({ title, value, detail, onOpen }: { title: string; value: Metric | null; detail?: string; onOpen: () => void }) {
  return <article className="rag-overview-stat">
    <span className="rag-overview-label">{title}</span>
    <strong className="rag-overview-number">{value?.count ?? '—'}</strong>
    <span className="rag-overview-hint">{value ? ragText('Records returned') : ragText('No snapshot available')}</span>
    {detail && <span className="rag-overview-detail">{detail}</span>}
    <button type="button" className="rag-overview-link" onClick={onOpen}>{ragText("Open")} {title} <span aria-hidden="true">→</span></button>
  </article>;
}
export function OverviewPage({api,navigate,profile}: {api: Api; navigate: (page: Destination) => void; profile?: RbacProfile}) {
  const [snapshot,setSnapshot] = useState<OverviewSnapshot | null>(null);
  const [busy,setBusy] = useState(false);
  const [stopped,setStopped] = useState(false);
  const current = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    if (current.current) return;
    const controller = new AbortController(); current.current = controller;
    setBusy(true); setStopped(false); setSnapshot(null);
    try {
      const result = await readOverview(api,controller.signal,profile);
      if (current.current === controller) setSnapshot(result);
    } catch {
      if (current.current === controller) setStopped(true);
    } finally {
      if (current.current === controller) { current.current = null; setBusy(false); }
    }
  }, [api,profile]);
  useEffect(() => {
    let disposed = false;
    // Defer the initial read so a StrictMode setup/cleanup does not start a duplicate request.
    Promise.resolve().then(() => { if (!disposed) void load(); });
    return () => { disposed = true; const pending = current.current; current.current = null; pending?.abort(); };
  }, [load]);
  const can = (page: Destination) => permitsPage(profile,page);
  const failed = snapshot ? [snapshot.documents,snapshot.conversations,snapshot.artifacts,snapshot.workflows,snapshot.jobs,snapshot.provider].filter(v => v === null).length : 0;
  const ready = snapshot?.documents?.matched;
  const active = snapshot?.workflows?.matched;
  const jobs = snapshot?.jobs?.matched;
  return <section className="rag-overview" aria-labelledby="overview-title">
    <div className="rag-overview-heading">
      <div><p className="rag-overview-eyebrow">{ragText("WORKSPACE / OVERVIEW")}</p><h2 id="overview-title">{ragText("Your workspace")}</h2><p>{ragText("Manage your knowledge, AI conversations, artifacts and automated workflows.")}</p></div>
      <div className="rag-overview-controls">
        <button type="button" onClick={() => void load()} disabled={busy}>{busy ? ragText('Loading snapshot…') : snapshot ? ragText('Refresh overview') : ragText('Load overview')}</button>
        {busy && <button type="button" className="rag-overview-link" onClick={() => current.current?.abort()}>{ragText("Stop loading")}</button>}
      </div>
    </div>
    <p className="rag-overview-status" role="status" aria-live="polite">
      {busy ? ragText('Refreshing your workspace statistics…') : stopped ? ragText("Refresh stopped. Load overview to try again.") : snapshot ? (
        <>
          <strong>{ragText("Last updated:")} <time dateTime={snapshot.refreshedAt}>
            {ragUpdatedAt(snapshot.refreshedAt)}
          </time></strong>
          <br />
          {failed > 0 && <> {failed} {failed === 1 ? ragText("section") : ragText("sections")} {ragText("unavailable.")}</>}
        </>
      ) : ragText('Preparing your workspace statistics…')}
    </p>
    <div className="rag-overview-stats">
      {can('documents') && <Count title={ragText("Documents")} value={snapshot?.documents ?? null} detail={typeof ready === 'number' ? `${ready} ${ragText("ready")}` : undefined} onOpen={() => navigate('documents')}/>}
      {can('chat') && <Count title={ragText("Conversations")} value={snapshot?.conversations ?? null} onOpen={() => navigate('chat')}/>}
      {can('create') && <Count title={ragText("Artifacts")} value={snapshot?.artifacts ?? null} onOpen={() => navigate('create')}/>}
      {can('workflows') && <Count title={ragText("Workflow runs")} value={snapshot?.workflows ?? null} detail={typeof active === 'number' ? `${active} ${ragText("active in returned runs")}` : undefined} onOpen={() => navigate('workflows')}/>}
    </div>
    <details open className="rag-overview-panel rag-activity-chart rag-overview-toggle">
      <summary>{ragText("Workspace activity")}</summary><p className="rag-overview-hint">{ragText("Counts in the loaded collections, not necessarily account totals.")}</p>
      {snapshot ? (() => {
        const rows = [['Documents', snapshot.documents], ['Conversations', snapshot.conversations], ['Artifacts', snapshot.artifacts], ['Workflow runs', snapshot.workflows]] as const;
        const max = Math.max(1, ...rows.map(([, value]) => value?.count ?? 0));
        return rows.map(([label, value]) => <div className="rag-chart-row" key={label}><span>{ragText(label)}</span>{value ? <progress aria-label={`${label}: ${value.count} returned records`} value={value.count} max={max}/> : <span className="muted">{ragText("Unavailable")}</span>}<strong>{value?.count ?? '—'}</strong></div>);
      })() : <p className="rag-overview-hint">{ragText("Load overview to display activity.")}</p>}
    </details>
    <div className="rag-overview-columns">
      <details className="rag-overview-panel rag-overview-toggle">
        <summary>{ragText("Knowledge & activity")}</summary><p className="rag-overview-hint">{ragText("Activity in the latest loaded records.")}</p>
        <div className="rag-overview-line"><span>{ragText("Ready documents")}</span><strong>{typeof ready === 'number' ? `${ready} / ${snapshot?.documents?.count}` : ragText('Unavailable')}</strong></div>
        {typeof ready === 'number' && snapshot?.documents && snapshot.documents.count > 0 && <progress aria-label={ragText("Ready documents in returned collection")} value={ready} max={snapshot.documents.count}/>}
        <div className="rag-overview-line"><span>{ragText("Queued / running generation jobs")}</span><strong>{jobs ?? 'Unavailable'}</strong></div>
        <div className="rag-overview-line"><span>{ragText("Returned generation job records")}</span><strong>{snapshot?.jobs?.count ?? 'Unavailable'}</strong></div>
        <div className="rag-overview-line"><span>{ragText("Active workflow runs returned")}</span><strong>{active ?? 'Unavailable'}</strong></div>
        {can('diagnostics') && <button className="rag-overview-link" type="button" onClick={() => navigate('diagnostics')}>{ragText("Open diagnostics →")}</button>}
      </details>
      <details className="rag-overview-panel rag-overview-toggle">
        <summary>{ragText("AI settings")}</summary>
        <p className="rag-overview-hint">{ragText("Configured model and provider.")}</p>
        <div className="rag-overview-line"><span>{ragText("Provider")}</span><strong>{snapshot?.provider?.provider ?? 'Unavailable'}</strong></div>
        <div className="rag-overview-line"><span>{ragText("Model")}</span><strong>{snapshot?.provider?.model ?? 'Unavailable'}</strong></div>
        <div className="rag-overview-line"><span>{ragText("Connectivity")}</span><strong>{ragText("Not tested by overview")}</strong></div>
        {can('observability') && <button className="rag-overview-link" type="button" onClick={() => navigate('observability')}>{ragText("View system details →")}</button>}
      </details>
    </div>
    <div className="rag-overview-columns">
      <details className="rag-overview-panel rag-overview-actions rag-overview-toggle">
        <summary>{ragText("Quick actions")}</summary>
        <div className="rag-overview-action-grid">
          {can('chat') && <button type="button" onClick={() => navigate('chat')}>{ragText("AI Assistant")} <span>{ragText("Ask questions and view conversations")}</span></button>}
          {can('documents') && <button type="button" onClick={() => navigate('documents')}>{ragText("Knowledge Library")} <span>{ragText("Manage and index your documents")}</span></button>}
          {can('create') && <button type="button" onClick={() => navigate('create')}>{ragText("Create Studio")} <span>{ragText("Generate and manage artifacts")}</span></button>}
          {can('workflows') && <button type="button" onClick={() => navigate('workflows')}>{ragText("Automation")} <span>{ragText("Configure and run AI workflows")}</span></button>}
          {can('retrieval') && <button type="button" onClick={() => navigate('retrieval')}>{ragText("Retrieval Lab")} <span>{ragText("Compare retrieval profiles")}</span></button>}
        </div>
      </details>
      {permits(profile,'diagnostics.read') && <details className="rag-overview-readiness rag-technical-details"><summary>{ragText("System readiness")}</summary><SystemReadinessPanel api={api}/></details>}
    </div>
  </section>;
}
