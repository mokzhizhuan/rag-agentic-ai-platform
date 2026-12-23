import { useTitleLanguage } from '../../TitleLanguage';
import { ragText } from './../../ragLanguage';
import { useEffect, useRef, useState } from 'react';
import type { Workspace } from '../../hooks/useWorkspace';
import './conversationOrganization.css';

type Folder = { id: number; name: string };
type Chat = { id: number; title: string; folder_id: number | null; pinned: boolean; archived: boolean; updated_at: string };
type TitleSuggestion = { id: number; title: string; method: string; expected_title: string };
type Listing = { conversations: Chat[]; folders: Folder[]; count: number; page: number };

export function ConversationSidebar({ workspace }: { workspace: Workspace }) {
    const { api, activeId, busy, conversations, removeChat, selectConversation,
        setGraphExecution, setActiveId, setChatFiles, setError, setMessages, setPendingQuestion,
        setStreamSources, setStreamStatus, setStreamText, setToolStatus } = workspace;
    const [open, setOpen] = useState(() => { try { return window.localStorage.getItem('rag.ui.chatsCollapsed') !== '1'; } catch { return true; } });
    const [width, setWidth] = useState(() => { try { const value = Number(window.localStorage.getItem('rag.ui.chatWidth')); return value >= 300 && value <= 420 ? value : 340; } catch { return 340; } });
    useEffect(() => { try { window.localStorage.setItem('rag.ui.chatsCollapsed', open ? '0' : '1'); window.localStorage.setItem('rag.ui.chatWidth', String(width)); } catch { /* optional preferences */ } }, [open, width]);
    const resize = useRef<{ x: number; width: number } | null>(null);
    const [recentOpen, setRecentOpen] = useState(true);
    const [pinnedOpen, setPinnedOpen] = useState(true);
    const [suggestion, setSuggestion] = useState<TitleSuggestion | null>(null);
    const [selecting, setSelecting] = useState(false);
    const [selected, setSelected] = useState<number[]>([]);
    const [batch, setBatch] = useState<TitleSuggestion[] | null>(null);
    const [batchUnchanged, setBatchUnchanged] = useState(0);
    const [batchFailed, setBatchFailed] = useState(0);
    const [batchMode, setBatchMode] = useState<'topic' | 'ollama'>('ollama');
    const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
    const [cancelRequested, setCancelRequested] = useState(false);
    const batchRun = useRef<{ cancelled: boolean } | null>(null);
    const mounted = useRef(true);
    useEffect(() => { mounted.current = true; return () => { mounted.current = false; if (batchRun.current) batchRun.current.cancelled = true; }; }, []);
    const [folderOpen, setFolderOpen] = useState(true);
    const [query, setQuery] = useState('');
    const [scope, setScope] = useState('all');
    const [archived, setArchived] = useState(false);
    const [page, setPage] = useState(1);
    const [size, setSize] = useState(20);
    const [revision, setRevision] = useState(0);
    const [listing, setListing] = useState<Listing | null>(null);
    const [loading, setLoading] = useState(true);
    const [changing, setChanging] = useState(false);
    const [error, setLocalError] = useState('');
    useEffect(() => {
        const controller = new AbortController();
        setLoading(true); setLocalError('');
        const timer = window.setTimeout(() => {
            const params = new URLSearchParams({ q: query, folder: scope, archived: archived ? '1' : '0', page: String(page), size: String(size) });
            void api('/api/chat/organization/?' + params.toString(), { signal: controller.signal }).then((data: Listing) => {
                if (!controller.signal.aborted) setListing(data);
            }).catch(() => {
                if (!controller.signal.aborted) { setListing(null); setLocalError('Could not load conversations. Retry.'); }
            }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
        }, 200);
        return () => { window.clearTimeout(timer); controller.abort(); };
    }, [api, conversations, query, scope, archived, page, size, revision]);
    useEffect(() => { setSelected([]); setBatch(null); setSuggestion(null); }, [scope, query, page, size, archived]);
    async function mutate(path: string, method: string, body?: object, resetScope = false) {
        if (busy || changing || batchRun.current) return;
        setChanging(true); setLocalError('');
        try {
            await api(path, { method, ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}) });
            setSuggestion(null); setBatch(null); setSelected([]);
            if (resetScope) { setScope('all'); setPage(1); }
            setRevision(v => v + 1);
        } catch { setLocalError('Change not completed. Check permissions or duplicate names.'); }
        finally { setChanging(false); }
    }
    async function improveTitle(c: Chat, mode: 'topic' | 'ollama') {
        if (busy || changing || loading || batchRun.current) return;
        setChanging(true); setLocalError(''); setSuggestion(null); setBatch(null);
        try {
            const result = await api(`/api/chat/organization/conversations/${c.id}/title/`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mode }) });
            if (!result.changed || result.title === result.expected_title) { setLocalError('No better title found. Try local AI or rename manually.'); return; }
            setSuggestion({ id: c.id, title: result.title, method: result.method, expected_title: result.expected_title });
        } catch { setLocalError('Could not suggest a title. Retry or rename manually.'); }
        finally { setChanging(false); }
    }
    async function previewBatch(all = false) {
        if (busy || changing || loading || batchRun.current || (!all && !selected.length)) return;
        const run = { cancelled: false };
        batchRun.current = run;
        setChanging(true); setLocalError(''); setBatch(null); setSuggestion(null);
        setBatchUnchanged(0); setBatchFailed(0); setCancelRequested(false); setProgress({ done: 0, total: 0 });
        const suggestions: TitleSuggestion[] = [];
        let unchanged = 0, failed = 0;
        try {
            const ids: number[] = all ? (await api('/api/chat/organization/titles/', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ scope: { q: query, folder: scope, archived } })
            })).ids : [...selected];
            if (!Array.isArray(ids) || ids.length > 500 || ids.some(id => !Number.isSafeInteger(id) || id <= 0) || new Set(ids).size !== ids.length) throw new Error('Invalid scope');
            if (mounted.current) setProgress({ done: 0, total: ids.length });
            for (let index = 0; index < ids.length; index++) {
                if (run.cancelled) break;
                const id = ids[index];
                try {
                    const result = await api(`/api/chat/organization/conversations/${id}/title/`, {
                        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mode: batchMode })
                    });
                    if (result.changed && typeof result.title === 'string' && result.title !== result.expected_title) {
                        suggestions.push({ id, title: result.title, expected_title: result.expected_title, method: result.method });
                    } else unchanged++;
                } catch { failed++; }
                if (mounted.current) setProgress({ done: index + 1, total: ids.length });
            }
            if (mounted.current) {
                setBatch(suggestions); setBatchUnchanged(unchanged); setBatchFailed(failed);
                if (run.cancelled) setLocalError('Suggestions stopped. Review the completed results below.');
            }
        } catch { if (mounted.current) setLocalError('Could not load matching conversations. Narrow the scope to at most 500 and retry.'); }
        finally {
            batchRun.current = null;
            if (mounted.current) { setChanging(false); setProgress(null); setCancelRequested(false); }
        }
    }
    async function applyBatch() {
        if (busy || changing || loading || batchRun.current || !batch?.length) return;
        const run = { cancelled: false };
        batchRun.current = run;
        setChanging(true); setLocalError('');
        let applied = 0;
        try {
            // Each group is atomic server-side, with an expected-title check.
            // Across groups, report partial completion and keep remaining previews.
            for (let index = 0; index < batch.length; index += 20) {
                if (run.cancelled) break;
                const changes = batch.slice(index, index + 20).map(({id, title, expected_title}) => ({id, title, expected_title}));
                const result = await api('/api/chat/organization/titles/', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ changes }) });
                if (result.updated !== changes.length) throw new Error('Unexpected update result');
                applied += changes.length;
            }
            if (mounted.current && !run.cancelled) { setBatch(null); setSelected([]); setSelecting(false); }
        } catch {
            if (mounted.current) { setBatch(batch.slice(applied)); setLocalError(`${applied} titles confirmed saved. Remaining titles not confirmed; refresh and preview again if a title changed.`); }
        } finally {
            batchRun.current = null;
            if (mounted.current) { setChanging(false); setRevision(v => v + 1); }
        }
    }
    function renameFolder(folder?: Folder) {
        const name = window.prompt(folder ? 'Rename folder' : 'New folder name', folder?.name ?? '');
        if (name?.trim()) void mutate(folder ? `/api/chat/folders/${folder.id}/` : '/api/chat/folders/', folder ? 'PATCH' : 'POST', { name: name.trim() });
    }
    const disabled = busy || changing || loading;
    const current = listing?.page ?? 1;
    const pages = Math.max(1, Math.ceil((listing?.count ?? 0) / size));
    function selectScope(next: string, showArchived = false) {
        setScope(next); setArchived(showArchived); setPage(1); setSuggestion(null);
    }
    function newChat() {
        setGraphExecution({ route: null, nodes: [], error: '' }); setActiveId(null); setMessages([]); setChatFiles([]); setStreamSources([]); setStreamStatus(''); setToolStatus(''); setStreamText(''); setPendingQuestion(''); setError('');
    }
    function dayGroup(value: string) {
        const date = new Date(value);
        if (!Number.isFinite(date.getTime())) return 'Older';
        const now = new Date();
        const days = (Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) - Date.UTC(date.getFullYear(), date.getMonth(), date.getDate())) / 86400000;
        return days <= 0 ? 'Today' : days === 1 ? 'Yesterday' : days <= 7 ? 'Previous 7 days' : 'Older';
    }
    const rows = listing?.conversations ?? [];
    const translated = useTitleLanguage(rows,disabled || !open);
    const renderChat = (c: Chat) => <div className={`chat-row ${activeId === c.id ? 'active' : ''}`} key={c.id}>
        {selecting && <input type="checkbox" className="conversation-select-chat" aria-label={'Select ' + c.title} checked={selected.includes(c.id)} disabled={disabled || (!selected.includes(c.id) && selected.length >= 20)} onChange={e => { const checked = e.target.checked; setBatch(null); setSelected(v => checked ? (v.includes(c.id) || v.length >= 20 ? v : [...v, c.id]) : v.filter(id => id !== c.id)); }} />}
        <button className="chat-link" title={c.title} aria-current={activeId === c.id ? 'true' : undefined} disabled={disabled} onClick={() => void selectConversation(c.id)}><span aria-hidden="true" className="chat-row-icon">{c.pinned ? '★' : '◇'}</span><span>{translated.title(c.title)}{translated.title(c.title)!==c.title && <small style={{display:"block",opacity:.75}}>{c.title}</small>}</span></button>
        <details className="conversation-menu"><summary title={ragText("Conversation actions")} aria-label={'Actions for ' + c.title}>⋯</summary><div>
            <button disabled={disabled} onClick={() => void improveTitle(c, 'topic')}>{ragText("Improve title (quick)")}</button>
            <button disabled={disabled} onClick={() => void improveTitle(c, 'ollama')}>{ragText("Suggest title with local AI")}</button>
            <button disabled={disabled} onClick={() => { const title = window.prompt('Conversation title', c.title); if (title?.trim()) void mutate(`/api/chat/organization/conversations/${c.id}/`, 'PATCH', { title: title.trim(), expected_title: c.title }); }}>{ragText("Rename")}</button>
            <label>{ragText("Move to folder")}<select disabled={disabled} value={c.folder_id ?? ''} onChange={e => void mutate(`/api/chat/organization/conversations/${c.id}/`, 'PATCH', { folder_id: e.target.value ? Number(e.target.value) : null })}><option value="">{ragText("Unfiled")}</option>{listing?.folders.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}</select></label>
            <button disabled={disabled} onClick={() => void mutate(`/api/chat/organization/conversations/${c.id}/`, 'PATCH', { pinned: !c.pinned })}>{c.pinned ? ragText('Unpin') : ragText('Pin')}</button>
            <button disabled={disabled} onClick={() => void mutate(`/api/chat/organization/conversations/${c.id}/`, 'PATCH', { archived: !c.archived })}>{c.archived ? ragText('Restore') : ragText('Archive')}</button>
            <button className="conversation-danger" disabled={disabled} onClick={() => void removeChat(c.id)}>{ragText("Delete")}</button>
        </div></details>
    </div>;
    const renderRows = () => <>
        {loading && <p role="status">{ragText("Loading conversations…")}</p>}
        {!loading && listing && <>
            {rows.some(c => c.pinned) && <><button type="button" className="conversation-group-heading" aria-expanded={pinnedOpen} onClick={() => setPinnedOpen(v => !v)}>{pinnedOpen ? '⌄' : '›'} {ragText("Pinned")}</button><div hidden={!pinnedOpen}>{rows.filter(c => c.pinned).map(renderChat)}</div></>}
            <button type="button" className="conversation-group-heading" aria-expanded={recentOpen} onClick={() => setRecentOpen(v => !v)}>{recentOpen ? '⌄' : '›'} {archived ? ragText('Archived') : ragText('Conversations')}</button>
            <div hidden={!recentOpen}>{['Today','Yesterday','Previous 7 days','Older'].map(group => {
                const items = rows.filter(c => !c.pinned && dayGroup(c.updated_at) === group);
                return items.length > 0 && <div key={group}><p className="conversation-date">{ragText(group)}</p>{items.map(renderChat)}</div>;
            })}</div>
            {!listing.count && <p className="muted">{ragText("No matching conversations")}</p>}
        </>}
    </>;
    const folderActive = !archived && scope !== 'all' && scope !== 'none';
    const clampWidth = (value: number) => Math.max(300, Math.min(420, value));
    return <aside className={`sidebar conversation-organizer${open ? '' : ' conversation-collapsed'}`} style={{ width: open ? width : 52 }}>
        <div className="conversation-header"><button type="button" className="conversation-icon-button" title={open ? ragText('Collapse conversations') : ragText('Expand conversations')} aria-label={open ? ragText('Collapse conversations') : ragText('Expand conversations')} aria-expanded={open} onClick={() => setOpen(v => !v)}><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"><rect x="3" y="4" width="18" height="16" rx="2"/><path d={open ? "M9 4v16m7-7-3-3 3-3" : "M9 4v16m4-7 3-3-3-3"}/></svg></button>{open && <strong>{ragText("Conversations")}</strong>}</div>
        <button type="button" className="conversation-new" title={ragText("New conversation")} aria-label={ragText("New conversation")} disabled={busy || changing} onClick={newChat}>{open ? ragText('+ New conversation') : '+'}</button>
        <div hidden={!open} className="conversation-body">{translated.control}
            <label className="conversation-search-label">{ragText("Search conversations")}<input type="search" disabled={changing} value={query} maxLength={160} onChange={e => { setQuery(e.target.value); setPage(1); }} placeholder={ragText("Find by title")} /></label>
            <div className="conversation-folder-heading"><button type="button" className="conversation-group-heading" aria-expanded={folderOpen} onClick={() => setFolderOpen(v => !v)}>{folderOpen ? '⌄' : '›'} {ragText("Folders")}</button><button type="button" className="conversation-icon-button" title={ragText("Create folder")} disabled={disabled} onClick={() => renameFolder()}>{ragText("+ Folder")}</button></div>
            <div className="conversation-batch-tools"><button type="button" className="conversation-icon-button" disabled={changing} aria-pressed={selecting} onClick={() => { setSelecting(v => !v); setSelected([]); setBatch(null); }}>{selecting ? ragText('Exit selection') : ragText('Organize titles')}</button>{selecting && <><label>{ragText("Title mode")} <select disabled={changing} value={batchMode} onChange={e => { setBatchMode(e.target.value === 'topic' ? 'topic' : 'ollama'); setBatch(null); }}><option value="ollama">{ragText("Intelligent AI (local)")}</option><option value="topic">{ragText("Quick naming")}</option></select></label><button type="button" className="conversation-icon-button" disabled={disabled || !selected.length} onClick={() => void previewBatch()}>{ragText("Suggest (")}{selected.length}/20)</button><button type="button" className="conversation-icon-button" disabled={disabled || !listing?.count} onClick={() => void previewBatch(true)}>{ragText("Suggest all (")}{listing?.count ?? 0})</button><small>{ragText("All matching conversations across pages (maximum 500). No changes until applied.")}</small></>}</div>
            <div className="conversation-scroll">
                <button type="button" className="conversation-scope" disabled={changing} aria-pressed={scope === 'all' && !archived} onClick={() => selectScope('all')}>{ragText("▤ All conversations")}</button>
                <button type="button" className="conversation-scope" disabled={changing} aria-pressed={scope === 'none' && !archived} onClick={() => selectScope('none')}>{ragText("◇ Unfiled")}</button>
                <div hidden={!folderOpen} className="conversation-folder-list">
                    {listing?.folders.map(f => <div className="conversation-folder-node" key={f.id}>
                        <div className="conversation-folder"><button type="button" className="conversation-scope" disabled={changing} aria-expanded={folderActive && scope === String(f.id)} aria-pressed={folderActive && scope === String(f.id)} onClick={() => selectScope(folderActive && scope === String(f.id) ? 'all' : String(f.id))}>{folderActive && scope === String(f.id) ? '⌄' : '›'} <span aria-hidden="true">▱</span> {f.name}</button><details className="conversation-menu folder-menu"><summary aria-label={'Folder actions for ' + f.name}>⋯</summary><div><button disabled={disabled} onClick={() => renameFolder(f)}>{ragText("Rename folder")}</button><button className="conversation-danger" disabled={disabled} onClick={() => { if (window.confirm('Delete folder? Conversations will be kept.')) void mutate(`/api/chat/folders/${f.id}/`, 'DELETE', undefined, true); }}>{ragText("Delete folder")}</button></div></details></div>
                        {folderActive && scope === String(f.id) && <div className="conversation-folder-children">{renderRows()}</div>}
                    </div>)}
                    {!listing?.folders.length && <p className="conversation-date">{ragText("No folders yet")}</p>}
                </div>
                {(!folderActive || !folderOpen) && renderRows()}
                <button type="button" className="conversation-scope conversation-archive" disabled={changing} aria-pressed={archived} onClick={() => selectScope('all', !archived)}>{ragText("▣ Archived conversations")}</button>
            </div>
            {error && <p role="alert" className="conversation-error">{error} <button disabled={changing} onClick={() => setRevision(v => v + 1)}>{ragText("Retry")}</button></p>}
            {progress ? <div role="status" className="conversation-suggestion"><span>{progress.total ? `Suggesting titles: ${progress.done} / ${progress.total}` : ragText("Finding matching conversations…")}</span><button type="button" disabled={cancelRequested} onClick={() => { if (batchRun.current) batchRun.current.cancelled = true; setCancelRequested(true); }}>{cancelRequested ? ragText("Stopping after current request…") : ragText("Cancel suggestions")}</button></div> : changing && <p role="status" className="conversation-date">{ragText("Updating conversation…")}</p>}
            {suggestion && <div className="conversation-suggestion" role="status"><small>{suggestion.method === 'ollama' ? ragText("Local AI suggestion") : ragText("Quick topic suggestion")}</small><strong>{suggestion.title}</strong><div className="conversation-suggestion-actions"><button disabled={busy || changing} onClick={() => void mutate(`/api/chat/organization/conversations/${suggestion.id}/`, 'PATCH', { title: suggestion.title, expected_title: suggestion.expected_title })}>{ragText("Use title")}</button><button disabled={changing} onClick={() => setSuggestion(null)}>{ragText("Dismiss")}</button></div></div>}
            {batch !== null && <div className="conversation-suggestion"><strong>{ragText("Review suggested titles")}</strong><small>{batch.filter(item => item.method === 'ollama').length} {ragText("local AI ·")} {batch.filter(item => item.method === 'topic').length} {ragText("quick/fallback ·")} {batchUnchanged} {ragText("unchanged ·")} {batchFailed} {ragText("failed")}</small><div className="conversation-batch-preview">{batch.map(item => <div key={item.id}><small>{item.expected_title}</small><strong>{item.title}</strong><small>{item.method === 'ollama' ? ragText("Local AI") : ragText("Quick / fallback")}</small><button type="button" disabled={changing} onClick={() => setBatch(old => old?.filter(value => value.id !== item.id) ?? null)}>{ragText("Exclude")}</button></div>)}{!batch.length && <small>{ragText("No changed suggestions. Check the counts above or try a different naming mode.")}</small>}</div><div className="conversation-suggestion-actions"><button disabled={disabled || !batch.length} onClick={() => void applyBatch()}>{ragText("Apply")} {batch.length} {ragText("titles")}</button><button disabled={changing} onClick={() => setBatch(null)}>{ragText("Dismiss")}</button></div></div>}
            {!loading && listing && <div className="conversation-pagination"><span className="conversation-range">{listing.count ? (current-1)*size+1 : 0}–{Math.min(current*size,listing.count)} {ragText("of")} {listing.count}</span><label>{ragText("Per page")} <select disabled={changing} value={size} onChange={e => { setSize(Number(e.target.value)); setPage(1); }}>{[10,20,50].map(n => <option key={n}>{n}</option>)}</select></label><div className="conversation-page-buttons"><button title={ragText("Previous page")} aria-label={ragText("Previous page")} disabled={disabled || current <= 1} onClick={() => setPage(current-1)}>‹</button><span>{current} / {pages}</span><button title={ragText("Next page")} aria-label={ragText("Next page")} disabled={disabled || current >= pages} onClick={() => setPage(current+1)}>›</button></div></div>}
        </div>
        {open && <div role="separator" aria-label={ragText("Resize conversation sidebar")} aria-orientation="vertical" aria-valuemin={300} aria-valuemax={420} aria-valuenow={width} tabIndex={0} className="conversation-resize" onPointerDown={e => { if (e.button !== 0) return; resize.current = { x: e.clientX, width }; e.currentTarget.setPointerCapture(e.pointerId); }} onPointerMove={e => { if (resize.current) setWidth(clampWidth(resize.current.width + e.clientX - resize.current.x)); }} onPointerUp={() => { resize.current = null; }} onPointerCancel={() => { resize.current = null; }} onLostPointerCapture={() => { resize.current = null; }} onKeyDown={e => { if (['ArrowLeft','ArrowRight','Home','End'].includes(e.key)) { e.preventDefault(); setWidth(v => e.key === 'Home' ? 300 : e.key === 'End' ? 420 : clampWidth(v + (e.key === 'ArrowRight' ? 10 : -10))); } }} />}
    </aside>;
}
