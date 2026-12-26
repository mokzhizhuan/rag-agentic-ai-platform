import { useCallback, useEffect, useRef, useState } from 'react';
import { ragText } from '../../ragLanguage';
import type { Api } from '../../services/api';
import './connectorPanel.css';

type Run = { status: string; error_code: string; counts: Record<string, number>; cancel_requested: boolean; next_attempt_at: string | null; finished_at: string | null };
type Item = { name: string; state: string; error_code: string; document_id: number | null };
type Connection = { id: string; name: string; kind: string; allowed: boolean; selection: string[]; items: Item[]; item_count: number; run: Run | null; last_success: string | null };
type State = { available: { id: string; name: string; kind: string }[]; connections: Connection[] };
type Files = { files: { name: string; size: number }[]; total: number; complete: boolean };

const root = '/api/connectors/';
const kinds: Record<string, string> = { folder: 'Shared folder', repository: 'Code repository' };
const runs: Record<string, string> = {
    queued: 'Waiting', running: 'Syncing', completed: 'Up to date', partial: 'Partly synced', failed: 'Sync failed', cancelled: 'Stopped',
};
const states: Record<string, string> = {
    current: 'Up to date', withdrawn: 'Hidden: access not confirmed', failed: 'Not updated', duplicate: 'Already in your library',
    excluded: 'You deleted this copy', deleted: 'Deleted at the source', removed: 'No longer selected',
};
const reasons: Record<string, string> = {
    access_revoked: 'Stopped because your access or role changed. Sign in again, or ask an administrator.',
    not_allowed: 'You no longer have access to this source.', access_denied: 'The source refused access. Its documents are hidden.', source_unavailable: 'The source did not answer. Nothing was removed.',
    source_busy: 'The source asked to wait. The sync continues later.', listing_incomplete: 'The source listed only part of its files. Nothing was removed.',
    source_looks_empty: 'The source looks empty. Nothing was removed.', file_too_large: 'This file is larger than 10 MB.', file_not_readable: 'This file is damaged or not supported.',
    file_not_indexed: 'This file could not be indexed. The previous version stays.', quota_reached: 'Your library is full.',
};
const counts: Record<string, string> = { added: 'added', updated: 'updated', renamed: 'renamed', removed: 'removed', failed: 'failed', unchanged: 'unchanged' };

export function ConnectorPanel({ api, onSynced }: { api: Api; onSynced?: () => void }) {
    const [state, setState] = useState<State | null>(null);
    const [picking, setPicking] = useState<{ id: string; files: Files | null; chosen: string[]; filter: string } | null>(null);
    const [leaving, setLeaving] = useState('');
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const wasActive = useRef(false);
    const load = useCallback(async (signal?: AbortSignal) => { const next: State = await api(root, { signal }); if (!signal?.aborted) setState(next); }, [api]);
    useEffect(() => { const c = new AbortController(); load(c.signal).catch(() => {}); return () => c.abort(); }, [load]);
    const active = !!state?.connections.some(c => c.run && ['queued', 'running'].includes(c.run.status));
    useEffect(() => {
        if (!active) { if (wasActive.current) onSynced?.(); wasActive.current = false; return; }
        wasActive.current = true;
        const timer = setInterval(() => { load().catch(() => {}); }, 3000);
        return () => clearInterval(timer);
    }, [active, load, onSynced]);
    if (!state || (!state.available.length && !state.connections.length)) return null;

    const act = async (work: () => Promise<unknown>) => {
        setBusy(true); setError('');
        try { await work(); await load(); } catch (e) { setError(e instanceof Error ? e.message : ''); } finally { setBusy(false); }
    };
    const send = (path: string, method: string, body?: unknown) => api(root + path, { method, ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
    const choose = (c: Connection) => act(async () => {
        setPicking({ id: c.id, files: null, chosen: c.selection, filter: '' });
        try { const files: Files = await api(`${root}${c.id}/files/`); setPicking(p => p && { ...p, files }); }
        catch { setPicking(null); throw new Error(ragText('The source could not be read. Try again later.')); }
    });
    const toggle = (name: string) => setPicking(p => p && { ...p, chosen: p.chosen.includes(name) ? p.chosen.filter(n => n !== name) : [...p.chosen, name] });
    const disconnect = (id: string, documents: 'keep' | 'delete') => act(async () => { await send(`${id}/?documents=${documents}`, 'DELETE'); setLeaving(''); onSynced?.(); });

    return <article className="connector-panel" aria-labelledby="connector-title">
        <h3 id="connector-title">{ragText('Connected sources')}</h3>
        <p className="muted">{ragText('Copies files you choose from places your administrator allows. Nothing is ever changed there.')}</p>
        {error && <p className="error" role="alert">{ragText(error)}</p>}
        {!!state.available.length && <div className="connector-actions">{state.available.map(s => <button type="button" key={s.id} disabled={busy} onClick={() => act(() => send('', 'POST', { source: s.id }))}>
            {ragText('Connect')}: {s.name} ({ragText(kinds[s.kind] ?? s.kind)})</button>)}</div>}
        {state.connections.map(c => {
            const run = c.run, working = !!run && ['queued', 'running'].includes(run.status);
            const summary = run && Object.entries(run.counts).filter(([k]) => k in counts).map(([k, n]) => `${n} ${ragText(counts[k])}`).join(', ');
            return <section key={c.id} aria-label={c.name}>
                <h4>{c.name} {c.kind && <small>{ragText(kinds[c.kind] ?? c.kind)}</small>}</h4>
                <p role="status">{!c.allowed ? ragText('You no longer have access to this source.') : run ? <><strong>{run.cancel_requested && working ? ragText('Stopping…') : ragText(runs[run.status] ?? run.status)}</strong>{summary && ` · ${summary}`}
                    {run.error_code && <> · {ragText(reasons[run.error_code] ?? 'The sync did not finish. Try again.')}</>}
                    {run.next_attempt_at && <> · {ragText('Next attempt')} {new Date(run.next_attempt_at).toLocaleTimeString()}</>}</> : ragText('Choose files to start.')}
                    {c.last_success && <> · {ragText('Last successful sync')} {new Date(c.last_success).toLocaleString()}</>}</p>
                <div className="connector-actions">
                    {c.allowed && <button type="button" disabled={busy} onClick={() => choose(c)}>{ragText('Choose files')}</button>}
                    {c.allowed && !!c.selection.length && !working && <button type="button" disabled={busy} onClick={() => act(() => send(`${c.id}/sync/`, 'POST'))}>{run && ['failed', 'partial'].includes(run.status) ? ragText('Try again') : ragText('Sync now')}</button>}
                    {working && <button type="button" disabled={busy || run!.cancel_requested} onClick={() => act(() => send(`${c.id}/stop/`, 'POST'))}>{ragText('Stop')}</button>}
                    <button type="button" disabled={busy} aria-expanded={leaving === c.id} onClick={() => setLeaving(leaving === c.id ? '' : c.id)}>{ragText('Disconnect')}</button>
                </div>
                {leaving === c.id && <div className="connector-confirm" role="group" aria-label={ragText('Disconnect')}>
                    <p>{ragText('What should happen to the copied documents?')}</p>
                    <div className="connector-actions">
                        {c.allowed && <button type="button" disabled={busy} onClick={() => disconnect(c.id, 'keep')}>{ragText('Keep them in my library')}</button>}
                        <button type="button" className="danger" disabled={busy} onClick={() => disconnect(c.id, 'delete')}>{ragText('Delete the copies')}</button>
                        <button type="button" disabled={busy} onClick={() => setLeaving('')}>{ragText('Cancel')}</button>
                    </div></div>}
                {picking?.id === c.id && <Picker files={picking.files} chosen={picking.chosen} filter={picking.filter} busy={busy} onFilter={filter => setPicking({ ...picking, filter })} onToggle={toggle}
                    onCancel={() => setPicking(null)} onSave={() => act(async () => { await send(`${c.id}/`, 'PUT', { selection: picking.chosen }); setPicking(null); })} />}
                {!!c.items.length && <details><summary>{ragText('Files')} ({c.item_count})</summary><ul>{c.items.map(i => <li key={i.name}><span>{i.name}</span> <strong>{ragText(states[i.state] ?? i.state)}</strong>
                    {i.error_code && <small> {ragText(reasons[i.error_code] ?? 'This file could not be read.')}</small>}</li>)}</ul></details>}
            </section>;
        })}
    </article>;
}

function Picker({ files, chosen, filter, busy, onFilter, onToggle, onCancel, onSave }: {
    files: Files | null; chosen: string[]; filter: string; busy: boolean; onFilter: (v: string) => void; onToggle: (name: string) => void; onCancel: () => void; onSave: () => void;
}) {
    if (!files) return <p role="status">{ragText('Loading...')}</p>;
    const folders = [...new Set(files.files.flatMap(f => f.name.split('/').slice(0, -1).map((_, i, parts) => parts.slice(0, i + 1).join('/') + '/')))].sort();
    const shown = [...folders, ...files.files.map(f => f.name)].filter(n => n.toLowerCase().includes(filter.trim().toLowerCase()));
    return <div className="connector-picker">
        <label>{ragText('Find a file or folder')}<input value={filter} onChange={e => onFilter(e.target.value)} /></label>
        <fieldset disabled={busy}><legend>{ragText('A chosen folder also copies files added to it later.')}</legend>
            {shown.slice(0, 200).map(name => {
                const covered = chosen.some(c => c !== name && c.endsWith('/') && name.startsWith(c));
                return <label key={name}><input type="checkbox" checked={covered || chosen.includes(name)} disabled={covered} onChange={() => onToggle(name)} /> {name}</label>;
            })}
        </fieldset>
        {(!files.complete || files.total > files.files.length || shown.length > 200) && <p>{ragText('Not every file is shown. Use the search or choose a folder.')}</p>}
        <div className="connector-actions"><button type="button" className="primary" disabled={busy} onClick={onSave}>{ragText('Save and sync')}</button><button type="button" disabled={busy} onClick={onCancel}>{ragText('Cancel')}</button></div>
    </div>;
}
