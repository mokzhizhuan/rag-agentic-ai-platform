import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type Keycloak from 'keycloak-js';
import { createApi } from '../../services/api';
import './workflows.css';
import { startVisiblePoll } from '../../services/phase1610';

type Step = 'retrieve' | 'approve' | 'synthesize' | 'evaluate';
type Definition = {schema: 1; steps: Step[]};
type Version = {number: number; definition: Definition; published: boolean};
type Workflow = {id: string; name: string; versions: Version[]};
type Run = {id: string; workflow_id: string; version: number; status: string; cursor: number; steps: Step[]; error_code: string; cancel_requested: boolean; created_at: string; answer?: string; question?: string; output_unavailable?: boolean; sources?: {citation_id: number; document_id: number; chunk_index: number; filename: string; page: number|null}[]; events?: {status: string; at: string; step?: Step; duration_ms?: number; generation_calls?: number}[]; evaluation?: Record<string, string|number>; approval?: {id: string; expires_at: string}|null};
const active = (r: Run) => ['queued','running','awaiting_approval'].includes(r.status);
const labels: Record<Step,string> = {retrieve:'Retrieve evidence',approve:'Human approval',synthesize:'Grounded answer',evaluate:'Literal citation evaluation'};
const root = '/api/workflows/';
const post = (body: unknown): RequestInit => ({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});

export function WorkflowPage({keycloak}: {keycloak: Keycloak}) {
    const api = useMemo(() => createApi(keycloak), [keycloak]);
    const [workflows,setWorkflows] = useState<Workflow[]>([]), [templates,setTemplates] = useState<Record<string,Step[]>>({});
    const [runs,setRuns] = useState<Run[]>([]), [detail,setDetail] = useState<Run|null>(null);
    const [selected,setSelected] = useState(''), [version,setVersion] = useState(0), [runId,setRunId] = useState('');
    const [name,setName] = useState(''), [template,setTemplate] = useState('knowledge-research');
    const [question,setQuestion] = useState(''), [ids,setIds] = useState('');
    const [busy,setBusy] = useState(false), [error,setError] = useState('');
    const revision = useRef(0), working = useRef(false), pending = useRef<{fingerprint:string; id:string}|null>(null);
    const pollingActive=useRef(false);
    const refresh = useCallback(async (id: string, signal?: AbortSignal) => {
        const rev = ++revision.current;
        const [defs, history, item] = await Promise.all([api(root+'definitions/',{signal}),api(root+'runs/',{signal}),id ? api(root+'runs/'+id+'/',{signal}) : Promise.resolve(null)]);
        if (rev !== revision.current || signal?.aborted) return;
        pollingActive.current=history.runs.some(active)||!!(item&&active(item));
        setWorkflows(defs.workflows); setTemplates(defs.templates); setRuns(history.runs); setDetail(item);
    },[api]);
    useEffect(() => {
        const controller = new AbortController();
        const stop=startVisiblePoll({read:()=>refresh(runId,controller.signal),active:()=>pollingActive.current,busy:()=>working.current,activeMs:5000,onError:()=>{if(!controller.signal.aborted)setError('Could not refresh workflows. Check the connection and refresh.');}});
        return () => { stop(); controller.abort(); revision.current++; };
    },[refresh,runId]);
    const mutate = async (fn:()=>Promise<void>) => {
        if (working.current) return;
        working.current=true; revision.current++; setBusy(true); setError('');
        try { await fn(); } catch(e) { setError(e instanceof Error?e.message:'Workflow request failed.'); }
        finally {working.current=false;setBusy(false);}
    };
    const w = workflows.find(x=>x.id===selected), v = w?.versions.find(x=>x.number===version);
    const spec = (): Definition => ({schema:1,steps:templates[template]});
    const create = () => mutate(async()=>{
        const item: Workflow = await api(root+'definitions/',post({name:name.trim(),definition:spec()}));
        setSelected(item.id);setVersion(1);setName('');await refresh(runId);
    });
    const revise = () => mutate(async()=>{
        const item: Version = await api(root+'definitions/'+selected+'/versions/',post(spec()));setVersion(item.number);await refresh(runId);
    });
    const publish = () => mutate(async()=>{await api(root+'definitions/'+selected+'/versions/'+version+'/publish/',post({}));await refresh(runId);});
    const start = () => mutate(async()=>{
        const document_ids=ids.trim()?ids.split(',').map(x=>{const s=x.trim();if(!/^[1-9][0-9]*$/.test(s)||!Number.isSafeInteger(Number(s))||Number(s)>2147483647)throw new Error('Enter positive integer document IDs.');return Number(s);}):null;
        if(document_ids && (document_ids.length>20||new Set(document_ids).size!==document_ids.length)) throw new Error('Select 1–20 distinct documents.');
        const body={workflow_id:selected,version,inputs:{question:question.trim(),document_ids}};
        const fingerprint=JSON.stringify(body);
        if(pending.current?.fingerprint!==fingerprint) pending.current={fingerprint,id:crypto.randomUUID()};
        const item: Run=await api(root+'runs/',post({...body,request_id:pending.current.id}));
        pending.current=null;setRunId(item.id);await refresh(item.id);
    });
    const action = (path: string,body:unknown) => mutate(async()=>{await api(root+'runs/'+runId+'/'+path,post(body));await refresh(runId);});
    return <section className="workflow-studio">
        <h2>AI Workflow Studio</h2><p>Local Ollama · Owner-isolated · Bounded sequential workflows. Published versions are immutable.</p>
        {error&&<p className="error" role="alert">{error}</p>}
        <div className="workflow-panels">
          <article><h3>Workflow definitions</h3>
            <label>Template<select value={template} onChange={e=>setTemplate(e.target.value)} disabled={busy}>{Object.keys(templates).map(t=><option key={t}>{t}</option>)}</select></label>
            <ol>{templates[template]?.map(s=><li key={s}>{labels[s]}</li>)}</ol>
            <label>New workflow name<input maxLength={100} value={name} onChange={e=>setName(e.target.value)}/></label>
            <button disabled={busy||!name.trim()||!templates[template]} onClick={create}>Create draft</button>
            <label>Workflow<select value={selected} disabled={busy} onChange={e=>{setSelected(e.target.value);setVersion(workflows.find(x=>x.id===e.target.value)?.versions[0]?.number??0);}}><option value="">Select a workflow</option>{workflows.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
            <label>Version<select value={version} disabled={busy||!w} onChange={e=>setVersion(Number(e.target.value))}><option value={0}>Select version</option>{w?.versions.map(x=><option key={x.number} value={x.number}>v{x.number} — {x.published?'Published':'Draft'}</option>)}</select></label>
            {v&&<ol>{v.definition.steps.map(s=><li key={s}>{labels[s]}</li>)}</ol>}
            <div className="workflow-actions"><button disabled={busy||!w||!templates[template]} onClick={revise}>Create new version</button><button disabled={busy||!v||v.published} onClick={publish}>Publish selected</button></div>
          </article>
          <article><h3>Start a run</h3><label>Question<textarea rows={4} maxLength={1000} value={question} onChange={e=>setQuestion(e.target.value)}/></label>
            <label>Optional document IDs (comma-separated)<input value={ids} onChange={e=>setIds(e.target.value)} placeholder="Blank = all my ready documents"/></label>
            <button disabled={busy||!v?.published||question.trim().length<2} onClick={start}>Start local workflow</button>
            <h3>Run history</h3><button disabled={busy} onClick={()=>mutate(()=>refresh(runId))}>Refresh</button>
            <label>Run<select value={runId} disabled={busy} onChange={e=>{revision.current++;setDetail(null);setRunId(e.target.value);}}><option value="">Select run</option>{runs.map(r=><option key={r.id} value={r.id}>{r.created_at.slice(0,19)} · {r.status} · {r.id.slice(0,8)}</option>)}</select></label>
          </article>
        </div>
        {detail&&detail.id===runId&&<article className="workflow-detail"><h3>Run detail</h3><p>{detail.status} · {detail.cursor}/{detail.steps.length} steps · v{detail.version}</p><p>{detail.question}</p>
            <ol>{detail.steps.map((s,i)=><li key={s}>{i<detail.cursor?'Done: ':i===detail.cursor?'Current: ':''}{labels[s]}</li>)}</ol>
            {detail.error_code&&<p role="status">{detail.error_code}</p>}
            {detail.approval&&<div><p>Approve local grounded synthesis using the retrieved evidence. This is not approval for external actions. Expires {detail.approval.expires_at}.</p><button disabled={busy} onClick={()=>action('approvals/'+detail.approval!.id+'/',{decision:'approve'})}>Approve</button> <button disabled={busy} onClick={()=>action('approvals/'+detail.approval!.id+'/',{decision:'reject'})}>Reject</button></div>}
            {active(detail)&&<button disabled={busy||detail.cancel_requested} onClick={()=>action('cancel/',{})}>{detail.cancel_requested?'Cancellation requested':'Cancel run'}</button>}
            {!active(detail)&&<button disabled={busy} onClick={()=>mutate(async()=>{await api(root+'runs/'+runId+'/',{method:'DELETE'});setRunId('');setDetail(null);await refresh('');})}>Delete run</button>}
            {detail.output_unavailable&&<p>Output withheld because source authorization or evidence changed.</p>}
            {detail.answer&&<><h4>Grounded output</h4><pre>{detail.answer}</pre><h4>Sources</h4><ul>{detail.sources?.map(s=><li key={s.citation_id}>[{s.citation_id}] {s.filename} · document {s.document_id}, chunk {s.chunk_index}{s.page!==null?`, page ${s.page}`:''}</li>)}</ul></>}
            {detail.evaluation&&Object.keys(detail.evaluation).length>0&&<><h4>Literal evaluation (not semantic correctness)</h4><pre>{JSON.stringify(detail.evaluation,null,2)}</pre></>}
            <h4>Execution events</h4><ul>{detail.events?.map((e,i)=><li key={i}>{e.status}{e.step?` · ${labels[e.step]}`:''}{e.duration_ms!==undefined?` · ${e.duration_ms} ms`:''}{e.generation_calls!==undefined?` · generation calls ${e.generation_calls}`:''}</li>)}</ul>
        </article>}
    </section>;
}
