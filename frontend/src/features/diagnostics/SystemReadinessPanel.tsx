import { ragText } from './../../ragLanguage';
import { useState } from 'react';
import type { Api } from '../../services/api';
import { useAgentData } from '../observability/AgentMetricsPanel';

type Check = {component:string;status:string;note:string;elapsed_ms?:number};
type Readiness = {schema:string;framework_routes:string[];checks:Check[]};
const labels:Record<string,string> = {django_api:'Django API',keycloak_session:'Authenticated session',postgresql:'PostgreSQL / pgvector',keycloak:'Keycloak JWKS endpoint',ollama:'Ollama endpoint',langflow:'Langflow endpoint',agent_transport:'Agent tool transport',agent_embeddings:'Agent embeddings',langflow_rag:'Langflow RAG workflow',openai:'OpenAI (optional)',agent_worker:'Durable Agent worker',generation_worker:'Generation worker',mcp_execution:'MCP tool execution'};
export function SystemReadinessPanel({api}:{api:Api}) {
    const [open,setOpen]=useState(false);
    const {data,error,loading,refresh}=useAgentData<Readiness>(api,'/api/diagnostics/system-readiness/',open);
    return <article className="diagnostics-card">
      <h3>{ragText("System Integration Readiness")}</h3>
      <p>{ragText("Manual local connectivity and configuration snapshot. No model inference, document search, workflow execution or cloud calls. Separate worker containers require CLI and end-to-end checks.")}</p>
      <button type="button" disabled={loading&&open} onClick={()=>setOpen(v=>!v)}>{open?ragText("Hide readiness"):ragText("Check local readiness")}</button>{' '}
      {open&&<button type="button" disabled={loading} onClick={refresh}>{ragText("Refresh readiness")}</button>}
      {open&&loading&&<p role="status">{ragText("Checking local services…")}</p>}
      {open&&error&&<p role="alert">{ragText("Readiness snapshot unavailable. Check the backend and your session.")}</p>}
      {open&&data&&<><p>{ragText("Supported framework routes (not health checks):")} {data.framework_routes.join(', ')}</p>
      <ul>{data.checks.map(c=><li key={c.component}><strong>{labels[c.component]??c.component}: {c.status.replaceAll('_',' ')}</strong>{c.elapsed_ms!=null?` · ${c.elapsed_ms.toFixed(2)} ms`:''}<p>{c.note}</p></li>)}</ul></>}
    </article>;
}
