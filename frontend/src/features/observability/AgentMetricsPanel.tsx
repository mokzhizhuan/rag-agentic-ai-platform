import { ragDisplay } from '../../ragLanguage';
import { ragText } from './../../ragLanguage';
import { useEffect, useState } from 'react';
import type { Api } from '../../services/api';
import './agentMetrics.css';

type Timing = {samples:number; average_ms:number|null};
type Trace = {embedding_cache?:string; mcp_spawn_ms?:number; mcp_discovery_ms?:number; mcp_rpc_ms?:number; scope_recheck_ms?:number; django_setup_ms?:number; embedding_ms?:number; embedding_inference_ms?:number; embedding_cache_lookup_ms?:number; retriever_import_ms?:number; vector_query_ms?:number; scope_query_ms?:number;sequence:number; node?:string; status?:string; tool?:string; tool_status?:string; tool_transport?:string; node_duration_ms?:number; tool_dispatch_ms?:number; tool_dispatched?:boolean; model_call_count?:number; tool_call_count?:number; retrieval_round?:number; retrieval_covered?:number; retrieval_requested?:number; retrieval_conflicts?:number};
type Coverage = {retrieval_round:number; retrieval_covered:number; retrieval_requested:number; retrieval_conflicts:number};
type Run = {id:string; mode:string; policy:string; status:string; error:string|null; created_at:string; wall_ms:number|null; trace_complete:boolean; truncated:boolean; events:Trace[]; nodes:Trace[]; tools:Trace[]; approvals:{tool:string;status:string;decision_ms:number|null;resume_ms:number|null}[]; model_calls_observed:number|null; coverage:Coverage|null; security_denials:number; preparation_ms:number[]};
type Summary = {embedding_cache?:Record<string,number>;performance_stages?:Record<string,Timing>;runs:number; statuses:Record<string,number>; terminal_runs:number; completion_rate:number|null; wall_time:Timing; node_metrics:({node:string;visits:number}&Timing)[]; tool_metrics:({tool:string;recorded_outcomes:number;successes:number;legacy_outcomes:number}&Timing)[]; approval_statuses:Record<string,number>; decision_time:Timing; resume_time:Timing; preparation_time:Timing; retrieval:{runs:number;covered:number;requested:number;conflicts:number;refined_runs:number;coverage_rate:number|null};security_denials:number;truncated_runs:number;failure_codes:Record<string,number>;observed_model_calls:number;model_count_samples:number};
type Metrics = {schema:string; limit:number; summary:Summary; runs:Run[]};
export const ms = (n:number|null|undefined) => n==null?'—':`${n.toLocaleString(undefined,{maximumFractionDigits:2})} ms`;
const pct = (n:number|null) => n==null?'—':`${(n*100).toFixed(1)}%`;
const timing = (t:Timing) => `${ms(t.average_ms)} (${t.samples} measured)`;

export function useAgentData<T>(api:Api,path:string,enabled=true) {
  const [data,setData]=useState<T|null>(null);
  const [error,setError]=useState(false);
  const [loading,setLoading]=useState(false);
  const [revision,setRevision]=useState(0);
  useEffect(()=>{
    if(!enabled)return;
    let disposed=false;const controller=new AbortController();
    setLoading(true);setError(false);setData(null);
    void api(path,{signal:controller.signal}).then(result=>{if(!disposed)setData(result as T);}).catch(()=>{if(!disposed)setError(true);}).finally(()=>{if(!disposed)setLoading(false);});
    return ()=>{disposed=true;controller.abort();};
  },[api,path,enabled,revision]);
  return {data:enabled?data:null,error,loading,refresh:()=>setRevision(v=>v+1)};
}

export function AgentMetricsPanel({api}:{api:Api}) {
  const [open,setOpen]=useState(false);
  const {data,error,loading,refresh}=useAgentData<Metrics>(api,'/api/observability/agents/',open);
  const s=data?.summary;
  return <section className="agent-metrics" aria-label={ragText("Durable agent observability")}>
    <h3>{ragText("Durable Agent Observability")}</h3>
    <p className="agent-metrics-muted">{ragText("Local, owner-scoped saved runs only. Advanced streaming and cloud traces remain in the existing execution history. No objectives, answers, document content or tool arguments are exported by this panel.")}</p>
    <button type="button" onClick={()=>setOpen(v=>!v)}>{open?ragText("Hide agent metrics"):ragText("Show agent metrics")}</button>
    {open&&<>
      <button type="button" disabled={loading} onClick={refresh}>{ragText("Refresh agent metrics")}</button>
      {loading&&<p role="status">{ragText("Loading agent metrics…")}</p>}{error&&<p role="alert">{ragText("Unable to retrieve agent metrics.")}</p>}
      {s&&data&&<>
        <p className="agent-metrics-muted">{ragText("Latest")} {data.limit} {ragText("saved runs at refresh time. Deleted runs are excluded. Historical timings not recorded appear as —. Recorded outcome counts include legacy events; they are not proof of all dispatch attempts.")}</p>
        <div className="agent-stat-grid">
          {[['Saved runs',s.runs],['Workflow completion',pct(s.completion_rate)],['Mean wall time',timing(s.wall_time)],['Structured evidence coverage',pct(s.retrieval.coverage_rate)],['Security-denial events',s.security_denials],['Approval decision time',timing(s.decision_time)]].map(([label,value])=><div className="agent-stat" key={label}><small>{label}</small><strong>{value}</strong></div>)}
        </div>
        <p>{ragText("Terminal runs:")} {s.terminal_runs} · {Object.entries(s.statuses).map(([k,v])=>`${k}: ${v}`).join(' · ')||'No saved runs'}</p>
        <p>{ragText("Observed model-call reservations:")} {s.observed_model_calls} {ragText("across")} {s.model_count_samples} {ragText("runs with counters. Missing counters are not zero.")}</p>
        <p>{ragText("Failure codes:")} {Object.entries(s.failure_codes).map(([k,v])=>`${k}: ${v}`).join(' · ')||'None recorded'}</p>
        <p>{ragText("Wall time includes queueing and human approval wait. Node and dispatch averages include only measured samples; dispatch duration is a subset of node time.")}</p>
        <h4>{ragText("Supervisor and specialist node visits")}</h4>
        <div className="agent-table-wrap"><table><thead><tr><th>{ragText("Node")}</th><th>{ragText("Visits")}</th><th>{ragText("Mean node duration")}</th></tr></thead><tbody>{s.node_metrics.map(n=><tr key={n.node}><td>{n.node}</td><td>{n.visits}</td><td>{timing(n)}</td></tr>)}</tbody></table></div>
        <h4>{ragText("Tool outcomes and dispatch latency")}</h4>
        <div className="agent-table-wrap"><table><thead><tr><th>{ragText("Tool")}</th><th>{ragText("Recorded outcomes")}</th><th>{ragText("Successes")}</th><th>{ragText("Legacy outcomes")}</th><th>{ragText("Mean dispatch duration")}</th></tr></thead><tbody>{s.tool_metrics.map(t=><tr key={t.tool}><td>{t.tool}</td><td>{t.recorded_outcomes}</td><td>{t.successes}/{t.recorded_outcomes} ({pct(t.successes/t.recorded_outcomes)})</td><td>{t.legacy_outcomes}</td><td>{timing(t)}</td></tr>)}</tbody></table></div>
        <h4>{ragText("Performance breakdown")}</h4>
        <p>{ragText("Embedding cache:")} {Object.entries(s.embedding_cache??{}).map(([k,v])=>`${k}: ${v}`).join(' · ')||'No measured samples'}</p>
        <p className="agent-metrics-muted">{ragText("Stage durations overlap: MCP RPC includes child setup, embedding and SQL work. Cache hits reuse only query vectors; documents are always searched again.")}</p>
        <div className="agent-table-wrap"><table><thead><tr><th>{ragText("Stage")}</th><th>{ragText("Mean measured duration")}</th></tr></thead><tbody>{Object.entries(s.performance_stages??{}).map(([k,v])=><tr key={k}><td>{k}</td><td>{timing(v)}</td></tr>)}</tbody></table></div>
        <h4>{ragText("Structured retrieval and human approval")}</h4>
        <p>{ragText("Completed structured runs:")} {s.retrieval.runs} {ragText("· Covered fields:")} {s.retrieval.covered}/{s.retrieval.requested} {ragText("· Conflicting fields:")} {s.retrieval.conflicts} {ragText("· Refined runs:")} {s.retrieval.refined_runs}</p>
        <p>{ragText("Approval records:")} {Object.entries(s.approval_statuses).map(([k,v])=>`${k}: ${v}`).join(' · ')||'None'}</p>
        <p>{ragText("Mean approval-to-consumption:")} {timing(s.resume_time)} {ragText("· Manual preparation:")} {timing(s.preparation_time)}</p>
        {s.truncated_runs>0&&<p role="status">{s.truncated_runs} {ragText("traces exceed the display limit; metrics are partial for these runs.")}</p>}
        <h4>{ragText("Saved execution traces")}</h4>
        {data.runs.map(r=><details className="agent-trace" key={r.id}><summary>{ragDisplay(r.mode)} · {r.policy} · {ragDisplay(r.status)} · {new Date(r.created_at).toLocaleString(document.documentElement.lang || undefined)}</summary>
          <p className="agent-metrics-muted">{ragText("Run")} {r.id} · {r.trace_complete?ragText("Terminal event recorded"):ragText("Active or incomplete trace")} {ragText("· Wall")} {ms(r.wall_ms)} {ragText("· Model calls observed")} {r.model_calls_observed??'—'}</p>
          {r.error&&<p>{ragText("Result code:")} {r.error}</p>}{r.security_denials>0&&<p>{ragText("Security denials:")} {r.security_denials}</p>}
          {r.coverage&&<p>{ragText("Last successful retrieval:")} {r.coverage.retrieval_covered}/{r.coverage.retrieval_requested} {ragText("fields · Round")} {r.coverage.retrieval_round} {ragText("· Conflicts")} {r.coverage.retrieval_conflicts}</p>}
          <div className="agent-table-wrap"><table><thead><tr><th>{ragText("Sequence")}</th><th>{ragText("Node / status")}</th><th>{ragText("Tool / outcome")}</th><th>{ragText("Node time")}</th><th>{ragText("Dispatch time")}</th><th>{ragText("Performance")}</th></tr></thead><tbody>{r.events.map(n=><tr key={n.sequence}><td>{n.sequence}</td><td>{n.node??'Lifecycle'} · {n.status??'—'}</td><td>{n.tool??'—'} {n.tool_dispatched===false?ragText("not dispatched"):n.tool_status??''} {n.tool_transport??''}</td><td>{ms(n.node_duration_ms)}</td><td>{ms(n.tool_dispatch_ms)}</td><td>{n.embedding_cache??'—'}{(['mcp_spawn_ms','mcp_discovery_ms','mcp_rpc_ms','django_setup_ms','retriever_import_ms','scope_query_ms','embedding_ms','embedding_inference_ms','embedding_cache_lookup_ms','vector_query_ms','scope_recheck_ms'] as const).filter(k=>n[k]!=null).map(k=><div key={k}>{k}: {ms(n[k])}</div>)}</td></tr>)}</tbody></table></div>
          {r.approvals.length>0&&<><h5>{ragText("Approval records")}</h5><div className="agent-table-wrap"><table><thead><tr><th>{ragText("Tool")}</th><th>{ragText("Status")}</th><th>{ragText("Decision")}</th><th>{ragText("Resume")}</th></tr></thead><tbody>{r.approvals.map((a,i)=><tr key={i}><td>{a.tool}</td><td>{a.status}</td><td>{ms(a.decision_ms)}</td><td>{ms(a.resume_ms)}</td></tr>)}</tbody></table></div></>}
        </details>)}
      </>}
    </>}
  </section>;
}
