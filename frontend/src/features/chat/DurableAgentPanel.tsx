import { runError, sourceNote } from '../shared/runErrors';
import { ragText } from './../../ragLanguage';
import { useEffect, useRef, useState } from 'react';
import type { Api } from '../../services/api';
import { PollRevision, agentCounterText, agentRetrievalText } from '../../services/integration';
import './durableAgent.css';
import { startVisiblePoll } from '../../services/requestPolling';

type Mode = 'single'|'multi'|'research';
type Approval = {id:string;tool:string;arguments:Record<string,string>;transport:string;status:string;expires_at:string};
type Run = {approval_policy?:'automatic'|'manual';approval?:Approval|null;id:string; mode?:Mode; resumable?:boolean; retry_at?:string|null; objective:string; status:string; cancel_requested:boolean; error_code:string; answer?:string; sources?:{filename:string;document_id:number;chunk_index:number;page:number|null;citation_id?:number;availability?:'removed'|'changed';conflict?:boolean;path?:{filename:string;entity:string}[]}[]; events?:{node?:string;status:string;error_code?:string;tool?:string;tool_status?:string;tool_transport?:'mcp';tool_error_code?:string;task_count?:number;iteration_count?:number;tool_call_count?:number;model_call_count?:number;retrieval_round?:number;retrieval_requested?:number;retrieval_covered?:number;retrieval_conflicts?:number;found?:number;queries?:number;conflicts?:number}[]};
const researchText = (e:{found?:number;queries?:number;conflicts?:number}) => [e.queries!==undefined&&`${ragText('Searches')}: ${e.queries}`, e.found!==undefined&&`${ragText('Passages')}: ${e.found}`, e.conflicts!==undefined&&`${ragText('Disagreements')}: ${e.conflicts}`].filter(Boolean).join(', ');
const active = (r:Run) => ['queued','running','awaiting_approval'].includes(r.status);
export function DurableAgentPanel({api}:{api:Api}) {
    const [objective,setObjective]=useState('');
    const [mode,setMode]=useState<Mode>('single');
    const [policy,setPolicy]=useState<'automatic'|'manual'>('automatic');
    const [runs,setRuns]=useState<Run[]>([]);
    const [selected,setSelected]=useState<string|null>(null);
    const [detail,setDetail]=useState<Run|null>(null);
    const [error,setError]=useState('');
    const [busy,setBusy]=useState(false);
    const request=useRef<{id:string;objective:string;mode:string;policy:string}|null>(null);
    const locked=useRef(false);
    const pollRevision=useRef(new PollRevision());
    const apiRef=useRef(api); apiRef.current=api;
    const [revision,setRevision]=useState(0);
    useEffect(()=>{
        let disposed=false, pending=false, running=false;
        const abort=new AbortController();
        async function refresh(){
            if(pending||disposed||locked.current)return;
            pending=true;
            const version=pollRevision.current.capture();
            try {
                const list=await apiRef.current('/api/chat/agent-runs/',{signal:abort.signal});
                const item=selected?await apiRef.current(`/api/chat/agent-runs/${selected}/`,{signal:abort.signal}):null;
                if(!disposed&&pollRevision.current.isCurrent(version)&&!locked.current){running=list.runs.some(active)||!!(item&&active(item));setRuns(list.runs);setDetail(item);}
            }catch(e){if(!disposed&&pollRevision.current.isCurrent(version)&&!locked.current)throw e;}
            finally{pending=false;}
        }
        const stop=startVisiblePoll({read:refresh,active:()=>running,busy:()=>locked.current,activeMs:3000,onError:e=>setError(String(e))});
        return ()=>{disposed=true;stop();abort.abort();};
    },[selected,revision]);
    async function submit(){
        if(locked.current||objective.trim().length<2)return;
        pollRevision.current.invalidate();locked.current=true;setBusy(true);setError('');
        const text=objective.trim();
        try{
            if(!request.current||request.current.objective!==text||request.current.mode!==mode||request.current.policy!==policy)request.current={id:crypto.randomUUID(),objective:text,mode,policy};
            const run=await apiRef.current('/api/chat/agent-runs/',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({objective:text,request_id:request.current.id,mode,approval_policy:mode==='research'?'automatic':policy})});
            request.current=null;setObjective('');setSelected(run.id);setDetail(run);
        }catch(e){setError(String(e));}finally{setRevision(v=>v+1);locked.current=false;setBusy(false);}
    }
    async function action(kind:'delete'|'cancel'|'resume'){
        const remove=kind==='delete';
        if(!detail||detail.id!==selected||locked.current)return;
        pollRevision.current.invalidate();locked.current=true;setBusy(true);setError('');
        try{
            const item=await apiRef.current(`/api/chat/agent-runs/${detail.id}/${remove?'':kind+'/'}`,{method:remove?'DELETE':'POST'});
            if(remove){setSelected(null);setDetail(null);}else{setDetail(item);}
        }catch(e){setError(String(e));}finally{setRevision(v=>v+1);locked.current=false;setBusy(false);}
    }
    async function decide(decision:'approve'|'reject'){
        if(!detail||detail.id!==selected||!detail.approval||detail.status!=='awaiting_approval'||locked.current)return;
        pollRevision.current.invalidate();locked.current=true;setBusy(true);setError('');
        try{
            const item=await apiRef.current(`/api/chat/agent-runs/${detail.id}/approvals/${detail.approval.id}/`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({decision})});
            setDetail(item);
        }catch(e){setError(String(e));}finally{setRevision(v=>v+1);locked.current=false;setBusy(false);}
    }
    const labels: Record<string,string> = {
        advanced_initialize:'Initialize authorized state', advanced_plan:'Plan / check budget',
        multi_supervisor:'Supervisor · delegate or finish', multi_knowledge:'Knowledge Agent', multi_calculation:'Calculation Agent', multi_general:'General Agent', multi_synthesis:'General Agent · synthesize', multi_verification:'Verification Agent',
        research_planner:ragText('Planner'), research_retriever:ragText('Retriever'), research_verifier:ragText('Verifier'), research_writer:ragText('Writer'),
        advanced_tool:'Execute tool', advanced_observe:'Observe tool result', advanced_finalize:'Finalize response'
    };
    return <section className="durable-agent" aria-label={ragText("Durable agent")}>
        <header className="durable-heading"><h3>{ragText("Durable Agent · Experimental")}</h3><span>{ragText("Local Ollama · PostgreSQL")}</span></header>
        <p className="durable-muted">{ragText("Independent queued runs. Objectives and results are stored privately in PostgreSQL; active checkpoints may contain evidence. Results are separate from chat history. Delete finished runs to remove their content.")}</p>
        <label className="durable-label" htmlFor="durable-mode">{ragText("Execution mode")}</label>
        <select id="durable-mode" value={mode} disabled={busy} onChange={e=>setMode(e.target.value as Mode)}><option value="single">{ragText("Single Agent")}</option><option value="multi">{ragText("Multi-Agent · Experimental")}</option><option value="research">{ragText("Research (compares documents)")}</option></select>
        {mode==='research'?<p className="durable-muted">{ragText("Four roles plan, search, write and check. They only read your documents. You can stop a run and continue it later from where it was.")}</p>:<>
        <label className="durable-label" htmlFor="durable-policy">{ragText("Tool approval policy")}</label>
        <select id="durable-policy" value={policy} disabled={busy} onChange={e=>setPolicy(e.target.value as 'automatic'|'manual')}><option value="automatic">{ragText("Automatic · existing read-only tools")}</option><option value="manual">{ragText("Human approval before each tool")}</option></select>
        <p className="durable-muted">{ragText("Manual mode pauses before each tool. Planning may use the local model before approval.")}</p></>}
        <label className="durable-label" htmlFor="durable-objective">{ragText("Agent objective")}</label>
        <textarea id="durable-objective" placeholder={ragText("Describe the task for your durable agent…")} rows={3} maxLength={1500} value={objective} disabled={busy} onChange={e=>setObjective(e.target.value)}/>
        {mode==='multi'&&<p className="durable-muted">{ragText("Structured agentic RAG example: Search my knowledge base for Project Atlas's database, authentication service and equipment unit price. Supports up to three of these fields or verification code; missing fields trigger focused searches.")}</p>}
        <div className="durable-actions">
            <button type="button" disabled={busy||objective.trim().length<2} onClick={()=>void submit()}>{mode==='research'?ragText("Start research"):mode==='multi'?ragText("Queue multi-agent run"):ragText("Queue durable run")}</button>
            <button type="button" className="durable-secondary" disabled={busy} onClick={()=>{pollRevision.current.invalidate();setRevision(v=>v+1);}}>{ragText("Refresh runs")}</button>
        </div>
        {error&&<p className="durable-error" role="alert">{error}</p>}
        <label className="durable-label" htmlFor="durable-history">{ragText("Run history")}</label>
        <select id="durable-history" value={selected||''} disabled={busy} onChange={e=>{pollRevision.current.invalidate();setDetail(null);setSelected(e.target.value||null);setError('');}}><option value="">{ragText("Select run")}</option>{runs.map(r=><option key={r.id} value={r.id}>{r.mode==='research'?ragText("Research"):r.mode==='multi'?ragText("Multi-agent"):ragText("Single agent")} · {r.status} — {r.objective.slice(0,80)}</option>)}</select>
        {detail&&detail.id===selected&&<div className="durable-detail">
            <div className="durable-heading"><h4>{detail.mode==='research'?ragText("Research"):detail.mode==='multi'?ragText("Multi-Agent Workflow"):ragText("Selected run")}</h4><span className={'durable-status durable-status-'+detail.status}>{detail.status}{detail.cancel_requested?ragText(" · cancellation requested"):''}</span></div>
            <p className="durable-objective">{detail.objective}</p>{detail.error_code&&<p className="durable-error">{runError(detail.error_code)}</p>}{detail.retry_at&&<p role="status">{ragText("Search or the model was not available. Next attempt:")} {new Date(detail.retry_at).toLocaleTimeString()}</p>}
            <div className="durable-actions">{active(detail)?<button type="button" className="durable-danger" disabled={busy||detail.cancel_requested} onClick={()=>void action('cancel')}>{ragText("Request backend cancellation")}</button>:<button type="button" className="durable-danger" disabled={busy} onClick={()=>{if(window.confirm('Delete this finished run and its history?'))void action('delete');}}>{ragText("Delete run")}</button>}{detail.resumable&&<button type="button" disabled={busy} onClick={()=>void action('resume')}>{ragText("Continue run")}</button>}</div>
            <p className="durable-muted">{ragText("Approval policy:")} {detail.approval_policy||'automatic'}</p>
            {detail.approval&&<div className="durable-approval" aria-live="polite">
                <h4>{detail.status==='awaiting_approval'?ragText("Human approval required"):ragText("Approved operation queued")}</h4>
                <p>{ragText("Tool:")} {detail.approval.tool} · {detail.approval.transport.toUpperCase()} {ragText("· read-only")}</p>
                {Object.entries(detail.approval.arguments).map(([key,value])=><p key={key}><strong>{key}: </strong><span>{value}</span></p>)}
                <p className="durable-muted">{ragText("Expires:")} {new Date(detail.approval.expires_at).toLocaleString()}</p>
                {detail.status==='awaiting_approval'&&<div className="durable-actions"><button type="button" disabled={busy||detail.cancel_requested} onClick={()=>void decide('approve')}>{ragText("Approve exact operation")}</button><button type="button" className="durable-danger" disabled={busy||detail.cancel_requested} onClick={()=>void decide('reject')}>{ragText("Reject and stop")}</button></div>}
            </div>}
            <h4>{ragText("Execution history")}</h4>
            <ol className="durable-events">{detail.events?.map((e,i)=><li key={i}><div><strong>{e.node?(labels[e.node]||e.node):e.status==='security_denied'?ragText("Security validation denied"):e.status==='recovered'?ragText('Continued after an interruption'):e.status==='retrying'?ragText('Waiting to try again'):e.status}</strong>{e.status==='security_denied'&&e.error_code&&<span className="durable-error"> · {e.error_code}</span>}{e.tool&&<span className={e.tool_status==='error'?'durable-error':'durable-tool'}> · {e.tool}{e.tool_status?` (${e.tool_status})`:''}{e.tool_transport==='mcp'?ragText(" · MCP"):''}{e.tool_error_code?` · ${e.tool_error_code}`:''}</span>}</div>{detail.mode==='research'?<span className="durable-muted">{researchText(e)}</span>:agentCounterText(e,detail.mode)&&<span className="durable-muted">{agentCounterText(e,detail.mode)}</span>}{agentRetrievalText(e)&&<div className="durable-muted">{agentRetrievalText(e)}</div>}</li>)}</ol>
            {detail.answer&&<div className="durable-result"><h4>{ragText("Saved result")}</h4><p>{detail.answer}</p></div>}
            {!!detail.sources?.length&&<div className="durable-sources"><h4>{ragText("Sources")}</h4>{detail.sources.map((s,i)=><p key={i}>[{s.citation_id??i+1}] {s.filename} {ragText("· chunk")} {s.chunk_index}{s.availability&&<strong> {sourceNote(s.availability)}</strong>}{s.conflict&&<strong> {ragText('Another document disagrees with this source')}</strong>}{!!s.path?.length&&<small> {ragText('Found through')}: {s.path.map(p=>`${p.filename} (${p.entity})`).join(', ')}</small>}</p>)}</div>}
        </div>}
    </section>;
}
