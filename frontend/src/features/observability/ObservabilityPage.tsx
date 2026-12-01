import { useCallback, useEffect, useMemo, useState } from 'react';
import type Keycloak from 'keycloak-js';
import { createApi } from '../../services/api';
import './observability.css';

type Run = { id: number; source: string; started_at: string; metadata: Record<string, string | number>; nodes: string[]; export_state: string; trace_id: string };
type Overview = { config: {enabled: boolean; configured: boolean; project: string}; runs: Run[]; daily_limit: number; monthly_limit: number };
export function ObservabilityPage({keycloak}: {keycloak: Keycloak}) {
  const api = useMemo(() => createApi(keycloak), [keycloak]);
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<number | null>(null);
  const refresh = useCallback(async () => {
    try { setData(await api('/api/observability/')); setError(''); }
    catch { setError('Unable to retrieve execution metadata. Check backend logs.'); }
  }, [api]);
  useEffect(() => { void refresh(); }, [refresh]);
  async function exportRun(id: number) {
    if (busy) return;
    setBusy(true); setError('');
    try { await api(`/api/observability/${id}/export/`, {method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({confirm:true})}); setSelected(null); await refresh(); }
    catch (e) { await refresh(); setError(String(e)); setSelected(null); }
    finally { setBusy(false); }
  }
  const runs = data?.runs ?? [];
  const durations = runs.map(r => r.metadata.duration_ms).filter((v): v is number => typeof v === 'number');
  return <section className="obs-page">
    <h2>AI Observability</h2>
    <div className="obs-card"><h3>LangSmith · metadata-only export</h3>
      <p>Local monitoring is enabled. Cloud export: {data ? (data.config.enabled && data.config.configured ? 'Available (manual only)' : 'Disabled') : 'Loading'}</p>
      <p>Project: {data?.config.project ?? '—'} · Application export attempts: {data?.daily_limit ?? 20}/day, {data?.monthly_limit ?? 500}/month (UTC, shared across users).</p>
      <p>No prompts, answers, document text or user identifiers are included in custom cloud metadata. SDK runtime information may accompany exports.</p>
      <button disabled={busy} onClick={() => void refresh()}>Refresh</button>
    </div>
    {error && <p role="alert">{error}</p>}
    <div className="obs-card"><h3>Latest 100 local executions</h3>
      <div className="obs-metrics"><span>Runs: {runs.length}</span><span>Errors: {runs.filter(r => r.metadata.status === 'error').length}</span><span>Average: {durations.length ? (durations.reduce((a,b)=>a+b,0)/durations.length).toFixed(2)+' ms' : '—'}</span></div>
      {!runs.length && <p>Run AI Chat or AI Benchmarks, then refresh.</p>}
      {runs.map(r => <details key={r.id} className="obs-run"><summary>{String(r.metadata.engine ?? '—')} · {r.source} · {String(r.metadata.status ?? '—')} · {String(r.metadata.duration_ms ?? '—')} ms · {new Date(r.started_at).toLocaleString()}</summary>
        <dl>{Object.entries(r.metadata).map(([k,v]) => <div key={k}><dt>{k}</dt><dd>{String(v)}</dd></div>)}</dl>
        {r.nodes.length > 0 && <p>Completed nodes: {r.nodes.join(' → ')}</p>}
        <p>Cloud state: {r.export_state} {r.trace_id}</p>
        {data?.config.enabled && data.config.configured && r.export_state === 'local' && <button disabled={busy} onClick={()=>setSelected(r.id)}>Export metadata</button>}
        {selected === r.id && <div><p>Submit this execution's allowed metrics to LangSmith? This uses one application quota reservation.</p><button disabled={busy} onClick={()=>void exportRun(r.id)}>Confirm export</button> <button disabled={busy} onClick={()=>setSelected(null)}>Cancel</button></div>}
      </details>)}
    </div>
  </section>;
}
