import { ragText } from './../../ragLanguage';
import { useEffect, useRef, useState } from 'react';
import type { Workspace } from '../../hooks/useWorkspace';
import '../../langgraph.css';

type Checkpoint = { id: string; created_at: string; turn_id: string | null; route: string | null; execution_path: string[]; completed: boolean };
type CheckpointInfo = { checkpoint_count: number; count_capped: boolean; checkpoints: Checkpoint[]; storage: string; scope: string };

export function GraphMemoryPanel({ workspace }: { workspace: Workspace }) {
    const { activeId, busy, fetchGraphCheckpoints, resetGraphCheckpoints } = workspace;
    const fetchRef = useRef(fetchGraphCheckpoints);
    fetchRef.current = fetchGraphCheckpoints;
    const [data, setData] = useState<CheckpointInfo | null>(null);
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(false);
    const [resetting, setResetting] = useState(false);
    const [revision, setRevision] = useState(0);
    useEffect(() => {
        let cancelled = false;
        if (activeId === null || busy) return;
        setLoading(true);
        setError('');
        fetchRef.current(activeId).then(result => {
            if (!cancelled) setData(result);
        }).catch(e => {
            if (!cancelled) { setData(null); setError(String(e)); }
        }).finally(() => { if (!cancelled) setLoading(false); });
        return () => { cancelled = true; };
    }, [activeId, busy, revision]);
    async function reset() {
        if (activeId === null || busy || resetting || !window.confirm('Delete graph checkpoints for this conversation? Chat messages and AI Memory will be retained.')) return;
        setResetting(true);
        setError('');
        try { await resetGraphCheckpoints(activeId); setData(null); setRevision(v => v + 1); }
        catch (e) { setError(String(e)); }
        finally { setResetting(false); }
    }
    const latest = data?.checkpoints[0];
    return <section className="agent-workflow-panel graph-memory-panel">
        <div className="agent-workflow-heading"><strong>{ragText("LangGraph State & Memory")}</strong><small>{ragText("PostgreSQL · conversation-scoped")}</small></div>
        <p className="muted">{ragText("Workflow metadata only. Chat history and AI Memory remain in Django.")}</p>
        {activeId === null ? <p className="muted">{ragText("Send a message to create a persistent thread.")}</p> : <>
            <div className="graph-memory-actions">
                <span>{ragText("Checkpoints:")} {data ? `${data.checkpoint_count}${data.count_capped ? '+' : ''}` : '—'}</span>
                <button type="button" disabled={busy || loading || resetting} onClick={() => setRevision(v => v + 1)}>{ragText("Refresh")}</button>
                <button type="button" disabled={busy || loading || resetting || !data?.checkpoint_count} onClick={() => void reset()}>{ragText("Reset checkpoints")}</button>
            </div>
            {busy ? <p className="muted">{ragText("Executing; saved history refreshes after completion.")}</p> : loading ? <p className="muted">{ragText("Loading checkpoints…")}</p> : null}
            {error && <p className="agent-workflow-error" role="alert">{error}</p>}
            {latest && <><div className="agent-workflow-route">{ragText("Latest route:")} {latest.route || 'Not routed'} · {latest.completed ? ragText("Graph completed") : ragText("Incomplete graph")}</div>
                <div className="agent-workflow-path">{latest.execution_path.join(' → ') || 'Initial state'}</div></>}
            {data && <details><summary>{ragText("Checkpoint history (latest")} {data.checkpoints.length})</summary>
                {data.checkpoints.map(item => <div key={item.id} className="graph-checkpoint-row">
                    <small>{new Date(item.created_at).toLocaleString()} · {item.route || 'initial'} · {item.completed ? ragText("completed") : ragText("in progress")}</small>
                    <div>{item.execution_path.join(' → ') || 'Initial state'}</div>
                </div>)}
                {!data.checkpoints.length && <p className="muted">{ragText("No saved checkpoints.")}</p>}
            </details>}
        </>}
    </section>;
}
