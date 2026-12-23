import { ragText } from './../../ragLanguage';
import { fixtureActions } from '../../services/integration';
import { useState } from 'react';
import type { Api } from '../../services/api';
import { useAgentData } from '../observability/AgentMetricsPanel';
import '../observability/agentMetrics.css';

type Fixture = {case:string;objective:string;policy:string;expected:string;status:string;checks:Record<string,boolean>;run_id:string|null};
type Evaluation = {dataset:string;limit:number;sample_size:number;cases:Fixture[];passed:number;failed:number;scored:number;pass_rate:number|null};
export function AgentEvaluationPanel({api}:{api:Api}) {
  const [open,setOpen]=useState(false);
  const {data,error,loading,refresh}=useAgentData<Evaluation>(api,'/api/observability/agent-evaluation/',open);
  return <section className="agent-metrics" aria-label={ragText("Agent fixture evaluation")}>
    <h3>{ragText("Agent Fixture Evaluation")}</h3>
    <p className="agent-metrics-muted">{ragText("Deterministic checks of saved Multi-Agent runs against a versioned synthetic dataset. Separate from RAGAS; does not execute agents, contact models or verify semantic citation entailment. Atlas and Unknown987 cases assume your synthetic fixture data is unchanged.")}</p>
    <button type="button" onClick={()=>setOpen(v=>!v)}>{open?ragText("Hide fixture evaluation"):ragText("Show fixture evaluation")}</button>
    {open&&<><button type="button" disabled={loading} onClick={refresh}>{ragText("Refresh fixture evaluation")}</button>
      {loading&&<p role="status">{ragText("Scoring saved fixtures…")}</p>}{error&&<p role="alert">{ragText("Unable to retrieve agent fixture evaluation.")}</p>}
      {data&&<><p>{ragText("Dataset:")} {data.dataset} {ragText("· Sample:")} {data.sample_size} {ragText("of latest")} {data.limit} {ragText("saved runs. Latest exact objective and policy match per case; missing or incomplete cases are not scored.")}</p>
      <div className="agent-stat-grid"><div className="agent-stat"><small>{ragText("Scored cases")}</small><strong>{data.scored}/{data.cases.length}</strong></div><div className="agent-stat"><small>{ragText("Passed / failed")}</small><strong>{data.passed} / {data.failed}</strong></div><div className="agent-stat"><small>{ragText("Pass rate of scored cases")}</small><strong>{data.pass_rate==null?'—':`${(data.pass_rate*100).toFixed(1)}%`}</strong></div></div>
      {data.cases.map(c=><details className="agent-trace" key={c.case}><summary>{c.case} · {c.policy} · <strong className={'agent-fixture-'+c.status}>{c.status.replaceAll('_',' ')}</strong></summary>
        <p>{ragText("Fixture objective:")} <code>{c.objective}</code></p><p>{ragText("Expected:")} {c.expected}</p>
        <p>{ragText("Run in AI Chat → Durable Agent → Multi-Agent, policy:")} {c.policy}. {fixtureActions(c.case)}</p>
        <p className="agent-metrics-muted">{ragText("Matched run:")} {c.run_id??'Not observed'}</p>
        {Object.entries(c.checks).map(([name,ok])=><div key={name}>{name.replaceAll('_',' ')}: <strong className={ok?'agent-fixture-pass':'agent-fixture-fail'}>{ok?ragText("Pass"):ragText("Fail")}</strong></div>)}
        {!Object.keys(c.checks).length&&<p>{ragText("Not included in the pass-rate denominator.")}</p>}
      </details>)}
      </>}
    </>}
  </section>;
}
