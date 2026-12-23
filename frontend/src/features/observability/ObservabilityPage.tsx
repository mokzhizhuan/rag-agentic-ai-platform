import { ragDisplay } from '../../ragLanguage';
import { ragText } from './../../ragLanguage';
import { useCallback, useEffect, useMemo, useState } from 'react';
import type Keycloak from 'keycloak-js';
import { createApi } from '../../services/api';
import './observability.css';
import { AgentMetricsPanel } from './AgentMetricsPanel';

type Provider = 'langsmith' | 'langfuse';
const providers: Provider[] = ['langsmith', 'langfuse'];
const names = {langsmith:'LangSmith',langfuse:'Langfuse'};
type Export = {export_state: string; trace_id: string};
type Run = {id:number; source:string; started_at:string; metadata:Record<string, unknown>; nodes:string[]; exports:Record<Provider,Export>};
type Config = {enabled:boolean; configured:boolean; project?:string; base_url?:string; daily_used:number; monthly_used:number; daily_limit:number; monthly_limit:number};
type Overview = {providers:Record<Provider,Config>; runs:Run[]};
export function ObservabilityPage({keycloak}: {keycloak: Keycloak}) {
  const api = useMemo(() => createApi(keycloak), [keycloak]);
  const [data,setData] = useState<Overview|null>(null);
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(false);
  const [selected,setSelected] = useState<{id:number; provider:Provider}|null>(null);
  const refresh = useCallback(async () => {
    try { setData(await api('/api/observability/')); setError(''); }
    catch {setError('Unable to retrieve execution metadata. Check backend logs.');}
  },[api]);
  useEffect(()=>{void refresh();},[refresh]);
  async function exportRun(id:number,provider:Provider) {
    if(busy)return;
    setBusy(true);setError('');
    try {await api(`/api/observability/${id}/export/${provider}/`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({confirm:true})});await refresh();}
    catch(e){await refresh();setError(String(e));}
    finally{setBusy(false);setSelected(null);}
  }
  const runs=data?.runs??[];
  const durations=runs.map(r=>r.metadata.duration_ms).filter((v):v is number=>typeof v==='number'&&Number.isFinite(v)&&v>=0);
  return <section className="obs-page">
    <h2>{ragText("AI Observability")}</h2>
    <p>{ragText("Local monitoring is enabled. Cloud export is manual only.")}</p>
    <AgentMetricsPanel api={api}/>
    <div className="obs-providers">{providers.map(p=>{const c=data?.providers?.[p];return <div key={p} className="obs-card"><h3>{names[p]}</h3>
      <p>{!c?ragText("Loading"):!c.configured?ragText("Credentials missing"):c.enabled?ragText("Available (manual only)"):ragText("Disabled")}</p>
      <p>{c?.project??c?.base_url??'—'}</p>
      <p>{ragText("Daily attempts:")} {c?.daily_used??'—'} / {c?.daily_limit??20}</p><p>{ragText("Monthly attempts:")} {c?.monthly_used??'—'} / {c?.monthly_limit??500}</p>
    </div>;})}</div>
    <p>{ragText("Quotas are per provider, UTC, shared across users. Only allowlisted metadata is exported; SDK runtime information may accompany it. Submitted means SDK call completed, not confirmed cloud ingestion.")}</p>
    <button disabled={busy} onClick={()=>void refresh()}>{ragText("Refresh")}</button>
    {error&&<p role="alert">{error}</p>}
    <div className="obs-card"><h3>{ragText("Latest 100 local executions")}</h3>
      <div className="obs-metrics"><span>{ragText("Runs:")} {runs.length}</span><span>{ragText("Errors:")} {runs.filter(r=>r.metadata.status==='error').length}</span><span>{ragText("Interrupted:")} {runs.filter(r=>r.metadata.status==='interrupted').length}</span><span>{ragText("Mean recorded pipeline duration:")} {durations.length?(durations.reduce((a,b)=>a+b,0)/durations.length).toFixed(2)+' ms':'—'} ({durations.length}/{runs.length} {ragText("measured)")}</span></div>
      <p>{ragText("Missing pipeline durations are excluded. Durable agent wall time, tool latency and approval waiting are shown separately above.")}</p>
      {!runs.length&&<p>{ragText("Run AI Chat or AI Benchmarks, then refresh.")}</p>}
      {runs.map(r=><details key={r.id} className="obs-run"><summary>#{r.id} · {ragDisplay(String(r.metadata.engine??'—'))} · {ragDisplay(r.source)} · {ragDisplay(String(r.metadata.status??'—'))} · {String(r.metadata.duration_ms??'—')} ms · {new Date(r.started_at).toLocaleString(document.documentElement.lang || undefined)}</summary>
        <dl>{Object.entries(r.metadata).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{String(v)}</dd></div>)}</dl>
        {r.nodes.length>0&&<p>{ragText("Completed nodes:")} {r.nodes.join(' → ')}</p>}
        <div className="obs-providers">{providers.map(p=>{const e=r.exports?.[p];const c=data?.providers?.[p];return <div key={p} className="obs-export"><strong>{names[p]}</strong><p>{ragText("Cloud state:")} {e?.export_state??'—'}</p>{e?.trace_id&&<p>{ragText("Trace ID:")} {e.trace_id}</p>}
          {e?.export_state==='submitted'&&<p>{ragText("Verify delivery in the provider dashboard.")}</p>}
          {c?.enabled&&c.configured&&e?.export_state==='local'&&<button disabled={busy||c.daily_used>=c.daily_limit||c.monthly_used>=c.monthly_limit} onClick={()=>setSelected({id:r.id,provider:p})}>{ragText("Export to")} {names[p]}</button>}
          {selected?.id===r.id&&selected.provider===p&&<div><p>{ragText("Submit approved metrics to")} {names[p]}{ragText("? This reserves one export attempt.")}</p><button disabled={busy} onClick={()=>void exportRun(r.id,p)}>{ragText("Confirm export")}</button> <button disabled={busy} onClick={()=>setSelected(null)}>{ragText("Cancel")}</button></div>}
        </div>;})}</div>
      </details>)}
    </div>
  </section>;
}
