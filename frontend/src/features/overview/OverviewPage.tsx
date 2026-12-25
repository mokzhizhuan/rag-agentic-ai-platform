import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { i18n, ragText, ragUpdatedAt } from './../../ragLanguage';
import type { Workspace } from '../../hooks/useWorkspace';
import type { Page } from '../../services/routes';
import { permits, permitsPage, type RbacProfile } from '../../services/rbacCandidate';
import { otherOf, summarise, totalOf } from './activity';
import { ActivityChart } from './ActivityChart';
import { countOf, readDashboard, type DashboardSnapshot } from './dashboardData';
import './dashboard.css';

const ranges = [7, 14, 30];
/** What each recorded error code means and what to do about it. */
const reasons: Record<string, string> = {
  provider_unavailable: 'The AI provider did not respond. Check that it is running or try another one.',
  provider_rate_limited: 'The provider limit was reached. Wait or choose another provider.',
  partial_answer: 'The provider stopped partway through the answer.',
  invalid_calculation: 'The calculation could not be read.',
  conversation_busy: 'The conversation was already answering another question.',
  edit_unavailable: 'The edited message no longer had a reply to replace.',
};
const seconds = (ms: number) => new Intl.NumberFormat(i18n.language, { style: 'unit', unit: 'second', maximumFractionDigits: ms < 10000 ? 1 : 0 }).format(ms / 1000);
const size = (bytes: number) => new Intl.NumberFormat(i18n.language, { style: 'unit', unit: bytes < 1e6 ? 'kilobyte' : 'megabyte', maximumFractionDigits: 1 }).format(bytes / (bytes < 1e6 ? 1e3 : 1e6));

function Panel({ title, action, className = '', children }: { title: string; action?: ReactNode; className?: string; children: ReactNode }) {
  return <section className={`dash-panel ${className}`} aria-label={title}><header><h3>{title}</h3>{action}</header>{children}</section>;
}

export function OverviewPage({ workspace, navigate, profile, onAsk, onOpenChat }: {
  workspace: Workspace; navigate: (page: Page) => void; profile?: RbacProfile; onAsk: (text: string) => void; onOpenChat: (id: number) => void;
}) {
  const { api, docs, docsLoaded, conversations, busy: answering } = workspace;
  const [draft, setDraft] = useState('');
  const [days, setDays] = useState(14);
  const [snapshot, setSnapshot] = useState<DashboardSnapshot | null>(null);
  const [busy, setBusy] = useState(false);
  const current = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    if (current.current) return;
    const controller = new AbortController(); current.current = controller;
    setBusy(true);
    try {
      const result = await readDashboard(api, controller.signal, profile);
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
  const activity = useMemo(() => snapshot?.runs ? summarise(snapshot.runs, new Date(snapshot.refreshedAt), days) : null, [snapshot, days]);
  const library = { ready: docs.filter(doc => doc.status === 'ready').length, failed: docs.filter(doc => doc.status === 'failed').length };
  const waiting = docs.length - library.ready - library.failed;
  const submit = () => { if (draft.trim().length > 1 && !answering) onAsk(draft.trim()); };
  const missing = busy ? '…' : ragText('Unavailable');
  const link = (page: Page, text: string) => <button type="button" className="link" onClick={() => navigate(page)}>{ragText(text)}</button>;

  const running = countOf(snapshot?.workflows, 'queued', 'running');
  const approvals = countOf(snapshot?.workflows, 'awaiting_approval');
  const generating = countOf(snapshot?.jobs, 'queued', 'running');
  const figures = ([
    can('documents') && ['documents', 'Documents ready', docsLoaded ? `${library.ready}/${docs.length}` : missing, !docsLoaded ? '' : waiting ? `${waiting} ${ragText('being indexed')}` : ragText('Searchable by the assistant')],
    can('observability') && ['observability', 'Questions answered', activity?.answered ?? missing, activity ? `${ragText('Errors:')} ${activity.failed} · ${ragText('Stopped or unknown')}: ${otherOf(activity)}` : ''],
    can('observability') && ['observability', 'Typical answer time', activity ? activity.medianMs === null ? ragText('No data') : seconds(activity.medianMs) : missing, activity ? `${ragText('Median of answered questions')} (${activity.measured})` : ''],
    can('workflows') && ['workflows', 'Workflows running', snapshot?.workflows ? running : missing, snapshot?.workflows ? `${ragText('Recent runs')}: ${snapshot.workflows.count}` : ''],
    can('create') && ['create', 'Files created', snapshot?.artifacts?.count ?? missing, generating ? `${generating} ${ragText('being generated')}` : ragText('In Create Studio')],
  ].filter(Boolean)) as [Page, string, ReactNode, string][];
  const attention = ([
    can('documents') && library.failed > 0 && ['documents', library.failed, 'Documents that failed to index', 'Review'],
    can('documents') && !!snapshot?.outdated && ['documents', snapshot.outdated, 'Documents that need a search update', 'Update'],
    can('workflows') && approvals > 0 && ['workflows', approvals, 'Workflows waiting for approval', 'Review'],
    can('create') && countOf(snapshot?.jobs, 'failed') > 0 && ['create', countOf(snapshot?.jobs, 'failed'), 'Files that could not be generated', 'Review'],
  ].filter(Boolean)) as [Page, number, string, string][];
  // Say "nothing" only when every check that applies to this account has answered.
  const checked = !!snapshot && (!can('documents') || docsLoaded) && (!permits(profile, 'knowledge.write') || snapshot.outdated !== null) && (!permits(profile, 'workflow') || !!snapshot.workflows) && (!permits(profile, 'artifact.read') || !!snapshot.jobs);

  return <section className="dash" aria-labelledby="dash-title">
    <div className="dash-head">
      <h2 id="dash-title">{ragText('Dashboard')}</h2>
      <p role="status">{busy ? ragText('Refreshing…') : snapshot && <>{ragText('Last updated:')} <time dateTime={snapshot.refreshedAt}>{ragUpdatedAt(snapshot.refreshedAt)}</time></>}</p>
      {can('observability') && <label>{ragText('Period')}<select value={days} onChange={event => setDays(Number(event.target.value))}>{ranges.map(value => <option key={value} value={value}>{ragText(`Last ${value} days`)}</option>)}</select></label>}
      <button type="button" disabled={busy} onClick={() => { void load(); void workspace.refresh(); }}>{ragText('Refresh')}</button>
    </div>
    {can('chat') && <form className="dash-ask" onSubmit={event => { event.preventDefault(); submit(); }}>
      <label htmlFor="home-question">{ragText('Ask your library')}</label>
      <input id="home-question" maxLength={1500} autoComplete="off" value={draft} placeholder={ragText('What do your documents say about…')} onChange={event => setDraft(event.target.value)}/>
      <button className="primary" disabled={answering || draft.trim().length < 2}>{ragText('Ask')}</button>
    </form>}
    {figures.length > 0 && <ul className="dash-figures">{figures.map(([page, label, value, detail]) => <li key={label}><button type="button" onClick={() => navigate(page)}><span>{ragText(label)}</span><strong>{value}</strong><small>{detail}</small></button></li>)}</ul>}
    <div className="dash-grid">
      {can('observability') && <Panel className="dash-wide" title={ragText('Activity')} action={link('observability', 'View all runs')}>
        {!activity ? <p className="dash-empty">{busy ? ragText('Checking…') : ragText('Activity could not be loaded. Refresh to try again.')}</p>
          : totalOf(activity) === 0 ? <p className="dash-empty">{ragText('No questions in this period. Ask one to see activity here.')}</p>
          : <><ActivityChart activity={activity}/>{activity.truncated && <p className="dash-note">{ragText('Based on the latest 100 questions, so earlier days may be incomplete.')}</p>}
            {activity.errors.length > 0 && <details className="dash-table dash-errors"><summary>{ragText('Errors in this period')} ({activity.errors.length})</summary>
              <p className="dash-note">{ragText('This is history. An earlier error may no longer be a problem.')}</p>
              <ul>{activity.errors.slice(0, 20).map(run => <li key={run.id}><time dateTime={run.startedAt}>{ragUpdatedAt(run.startedAt)}</time><span>{ragText(reasons[run.reason] ?? 'No error details were recorded')}</span><small>{[run.engine, run.provider].filter(Boolean).join(' · ')}</small></li>)}</ul></details>}</>}
      </Panel>}
      <Panel title={ragText('Needs attention')}>
        {attention.length > 0 && <ul className="dash-alerts">{attention.map(([page, count, text, action]) => <li key={text}><strong>{count}</strong><span>{ragText(text)}</span><button type="button" onClick={() => navigate(page)} aria-label={`${ragText(action)}: ${ragText(text)} (${count})`}>{ragText(action)}</button></li>)}</ul>}
        {!attention.length && <p className="dash-empty">{checked ? ragText('Nothing needs your attention.') : busy || !snapshot ? ragText('Checking…') : ragText('Some checks could not be completed. Refresh to try again.')}</p>}
      </Panel>
      {can('chat') && <Panel className="dash-wide" title={ragText('Recent conversations')} action={link('chat', 'Open assistant')}>
        {conversations.length ? <ul className="dash-rows">{conversations.slice(0, 6).map(chat => <li key={chat.id}><button type="button" onClick={() => onOpenChat(chat.id)}><span>{chat.title}</span><time dateTime={chat.updated_at}>{ragUpdatedAt(chat.updated_at)}</time></button></li>)}</ul>
          : <p className="dash-empty">{ragText('Conversations you start will be listed here.')}</p>}
      </Panel>}
      {can('documents') && <Panel title={ragText('Knowledge library')} action={link('documents', docs.length ? 'Add documents' : 'Upload a document')}>
        {docs.length ? <div className="dash-library">
          <div className="dash-meter" aria-hidden="true">{([['ok', library.ready], ['wait', waiting], ['bad', library.failed]] as const).map(([kind, count]) => count > 0 && <i key={kind} className={`dash-${kind}`} style={{ flexGrow: count }}/>)}</div>
          <dl>
            <div><dt className="dash-key dash-key-ok">{ragText('Ready')}</dt><dd>{library.ready}</dd></div>
            {waiting > 0 && <div><dt className="dash-key dash-key-wait">{ragText('Being indexed')}</dt><dd>{waiting}</dd></div>}
            <div><dt className="dash-key dash-key-bad">{ragText('Failed')}</dt><dd>{library.failed}</dd></div>
            <div><dt>{ragText('Searchable passages')}</dt><dd>{new Intl.NumberFormat(i18n.language).format(docs.reduce((sum, doc) => sum + doc.chunk_count, 0))}</dd></div>
            <div><dt>{ragText('Total size')}</dt><dd>{size(docs.reduce((sum, doc) => sum + doc.byte_size, 0))}</dd></div>
            <div><dt>{ragText('Default model')}</dt><dd>{snapshot?.model ?? missing}</dd></div>
          </dl></div>
          : <p className="dash-empty">{ragText('No documents are ready yet. Upload one to get answers with sources.')}</p>}
      </Panel>}
    </div>
  </section>;
}
