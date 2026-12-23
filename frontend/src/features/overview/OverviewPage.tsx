import { ragText, ragUpdatedAt } from './../../ragLanguage';
import { useCallback, useEffect, useRef, useState } from 'react';
import type { Workspace } from '../../hooks/useWorkspace';
import type { Page } from '../../services/routes';
import { readOverview } from './dashboardData';
import type { OverviewSnapshot, Metric } from './dashboardData';
import { permitsPage, permits, type RbacProfile } from '../../services/rbacCandidate';
import { SystemReadinessPanel } from '../diagnostics/SystemReadinessPanel';

export function OverviewPage({ workspace, navigate, profile, onAsk, onOpenChat }: {
  workspace: Workspace; navigate: (page: Page) => void; profile?: RbacProfile; onAsk: (text: string) => void; onOpenChat: (id: number) => void;
}) {
  const { api, docs, conversations, busy: answering } = workspace;
  const [draft, setDraft] = useState('');
  const [snapshot, setSnapshot] = useState<OverviewSnapshot | null>(null);
  const [busy, setBusy] = useState(false);
  const current = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    if (current.current) return;
    const controller = new AbortController(); current.current = controller;
    setBusy(true);
    try {
      const result = await readOverview(api, controller.signal, profile);
      if (current.current === controller) setSnapshot(result);
    } catch { /* cancelled when leaving the page */ }
    finally { if (current.current === controller) { current.current = null; setBusy(false); } }
  }, [api, profile]);
  useEffect(() => {
    let disposed = false;
    // Defer the initial read so a StrictMode setup/cleanup does not start a duplicate request.
    Promise.resolve().then(() => { if (!disposed) void load(); });
    return () => { disposed = true; const pending = current.current; current.current = null; pending?.abort(); };
  }, [load]);
  const can = (page: Page) => permitsPage(profile, page);
  const ready = docs.filter(doc => doc.status === 'ready').length;
  const failed = docs.filter(doc => doc.status === 'failed').length;
  const rows = ([
    ['documents', 'Documents', snapshot?.documents, failed ? `${failed} ${ragText('failed to index')}` : ''],
    ['chat', 'Conversations', snapshot?.conversations, ''],
    ['create', 'Artifacts', snapshot?.artifacts, snapshot?.jobs?.matched ? `${snapshot.jobs.matched} ${ragText('being generated')}` : ''],
    ['workflows', 'Workflow runs', snapshot?.workflows, snapshot?.workflows?.matched ? `${snapshot.workflows.matched} ${ragText('active')}` : ''],
  ] as [Page, string, Metric | null | undefined, string][]).filter(([page]) => can(page));
  const submit = () => { if (draft.trim().length > 1 && !answering) onAsk(draft.trim()); };

  return <section className="home" aria-labelledby="home-title">
    {can('chat') && <form className="home-ask" onSubmit={event => { event.preventDefault(); submit(); }}>
      <h2 id="home-title"><label htmlFor="home-question">{ragText('Ask your library')}</label></h2>
      <div className="home-question"><textarea id="home-question" rows={2} maxLength={1500} value={draft} placeholder={ragText('What do your documents say about…')}
        onChange={event => setDraft(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); submit(); } }}/>
      <button className="primary" disabled={answering || draft.trim().length < 2}>{ragText('Ask')}</button></div>
      <p>{ready ? <>{ready} {ragText('documents ready to search.')} {ragText('Answers mark the passages they used, like')} <mark>[1]</mark></> : ragText('No documents are ready yet. Upload one to get answers with sources.')}
        {can('documents') && <> <button type="button" className="link" onClick={() => navigate('documents')}>{ready ? ragText('Add documents') : ragText('Upload a document')}</button></>}</p>
    </form>}
    {!can('chat') && <h2 id="home-title">{ragText('Your workspace')}</h2>}
    <div className="home-columns">
      {can('chat') && <div><h3>{ragText('Recent conversations')}</h3>
        {conversations.length ? <ul className="home-list">{conversations.slice(0, 6).map(chat => <li key={chat.id}><button type="button" onClick={() => onOpenChat(chat.id)}><span>{chat.title}</span><time dateTime={chat.updated_at}>{ragUpdatedAt(chat.updated_at)}</time></button></li>)}</ul>
          : <p className="muted">{ragText('Conversations you start will be listed here.')}</p>}</div>}
      <div><h3>{ragText('In this workspace')}</h3>
        <ul className="home-list">{rows.map(([page, label, value, detail]) => <li key={page}><button type="button" onClick={() => navigate(page)}><span>{ragText(label)}{detail && <small data-alert={page === 'documents'}>{detail}</small>}</span><strong>{value?.count ?? (busy ? '…' : ragText('Unavailable'))}</strong></button></li>)}
          <li><button type="button" onClick={() => navigate('models')}><span>{ragText('Default model')}</span><strong>{snapshot?.provider?.model ?? (busy ? '…' : ragText('Unavailable'))}</strong></button></li></ul>
        <p className="home-updated" role="status">{busy ? ragText('Refreshing…') : snapshot && <>{ragText('Last updated:')} <time dateTime={snapshot.refreshedAt}>{ragUpdatedAt(snapshot.refreshedAt)}</time></>} <button type="button" className="link" disabled={busy} onClick={() => void load()}>{ragText('Refresh')}</button></p></div>
    </div>
    {permits(profile, 'diagnostics.read') && <details className="rag-technical-details"><summary>{ragText('System readiness')}</summary><SystemReadinessPanel api={api}/></details>}
  </section>;
}
