import { runError } from '../shared/runErrors';
import { ragDisplay } from '../../ragLanguage';
import { ragText } from './../../ragLanguage';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type Keycloak from 'keycloak-js';
import { createApi } from '../../services/api';
import './workflows.css';
import { ToolPanel } from './ToolPanel';
import { startVisiblePoll } from '../../services/requestPolling';

import { buildDefinition, describe, documentScope, artifactPath, verifyBlob, engines, formats, labels } from './workflowContracts';
import type { Step, Definition, Row, Engine, Format, ToolConfig, Artifact } from './workflowContracts';
type Version = {number: number; definition: Definition; published: boolean};
type Workflow = {id: string; name: string; versions: Version[]};
type Run = {id: string; workflow_id: string; version: number; status: string; cursor: number; steps: Step[]; error_code: string; cancel_requested: boolean; created_at: string; answer?: string; question?: string; output_unavailable?: boolean; sources?: {citation_id: number; document_id: number; chunk_index: number; filename: string; page: number|null}[]; events?: {status: string; at: string; step?: Step; duration_ms?: number; generation_calls?: number}[]; evaluation?: Record<string, string|number>; schema?:number; engine?:string; provider?:string; configurable_steps?:Row[]; provenance?:Record<string,unknown>; tool_results?:unknown[]; artifact?:Artifact|null; approval?: {id: string; expires_at: string; target?:unknown}|null};
const active = (r: Run) => ['queued','running','awaiting_approval'].includes(r.status);
const root = '/api/workflows/';
const post = (body: unknown): RequestInit => ({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});

export function WorkflowPage({keycloak}: {keycloak: Keycloak}) {
    const api = useMemo(() => createApi(keycloak), [keycloak]);
    const [workflows,setWorkflows] = useState<Workflow[]>([]), [templates,setTemplates] = useState<Record<string,Step[]>>({});
    const [runs,setRuns] = useState<Run[]>([]), [detail,setDetail] = useState<Run|null>(null);
    const [selected,setSelected] = useState(''), [version,setVersion] = useState(0), [runId,setRunId] = useState('');
    const [name,setName] = useState(''), [template,setTemplate] = useState('knowledge-research');
    const [schema,setSchema] = useState(1), [engine,setEngine] = useState<Engine>('langchain');
    const [approval,setApproval] = useState(true), [evaluate,setEvaluate] = useState(true), [format,setFormat] = useState<Format>('json');
    const [tools,setTools] = useState<ToolConfig[]>([]);
    const [downloadNote,setDownloadNote] = useState('');
    const [question,setQuestion] = useState(''), [ids,setIds] = useState('');
    const [busy,setBusy] = useState(false), [error,setError] = useState('');
    const revision = useRef(0), working = useRef(false), pending = useRef<{fingerprint:string; id:string}|null>(null);
    const pollingActive=useRef(false);
    const [workflowCapacity,setCapacity]=useState<{full:boolean;history_full:boolean}|null>(null);
    const [offline,setOffline]=useState(false);
    const [retryAt,setRetryAt]=useState(0);
    const [notice,setNotice]=useState('');
    const watched=useRef(new Set<string>());
    useEffect(()=>{
        if(!retryAt)return;
        const timer=setTimeout(()=>setRetryAt(0),Math.max(0,retryAt-Date.now()));
        return ()=>clearTimeout(timer);
    },[retryAt]);
    const refresh = useCallback(async (id: string, signal?: AbortSignal, definitions=true) => {
        const rev = ++revision.current;
        const [defs, history, item] = await Promise.all([definitions?api(root+'definitions/',{signal}):Promise.resolve(null),api(root+'runs/?capacity=1',{signal}),id ? api(root+'runs/'+id+'/',{signal}) : Promise.resolve(null)]);
        if (rev !== revision.current || signal?.aborted) return;
        const rows:Run[]=history.runs;
        const cap=history.capacity;
        if(!cap)throw new Error("Workflow capacity unavailable");
        setCapacity(cap);
        setOffline(false);
        pollingActive.current=cap.full||rows.some(active)||!!(item&&active(item));
        for(const j of (item?[item,...rows.filter(x=>x.id!==item.id)]:rows)){
            if(active(j)) watched.current.add(j.id);
            else if(watched.current.delete(j.id)&&j.status==='completed') setNotice(j.id);
        }
        if(defs){setWorkflows(defs.workflows); setTemplates(defs.templates);} setRuns(history.runs); setDetail(item);
    },[api]);
    useEffect(() => {
        const controller = new AbortController(); let initial=true;
        const stop=startVisiblePoll({read:async()=>{await refresh(runId,controller.signal,initial);initial=false;},active:()=>pollingActive.current,busy:()=>working.current,activeMs:3000,onError:()=>{if(!controller.signal.aborted)setOffline(true);}});
        return () => { stop(); controller.abort(); revision.current++; };
    },[refresh,runId]);
    const mutate = async (fn:()=>Promise<void>) => {
        if (working.current) return;
        working.current=true; revision.current++; setBusy(true); setError('');
        try { await fn(); } catch(e) { setError(e instanceof Error?e.message:'Workflow request failed.'); }
        finally {working.current=false;setBusy(false);}
    };
    const w = workflows.find(x=>x.id===selected), v = w?.versions.find(x=>x.number===version);
    const spec = (): Definition => {
        if(schema<=2) {const steps=templates[template];if(!steps) throw new Error('Select a template.');return buildDefinition(schema,engine,steps.includes('approve'),steps.includes('evaluate'),[],format);}
        return buildDefinition(schema,engine,schema>=4||approval,evaluate,schema>=4?tools:[],format);
    };
    let preview:Definition|null=null;try {preview=spec();} catch { /* incomplete draft */ }
    const updateTool=(i:number,patch:Partial<ToolConfig>)=>setTools(old=>old.map((t,j)=>i===j?{...t,...patch}:t));
    const download=()=>mutate(async()=>{
        setDownloadNote('');
        if(!detail||detail.id!==runId||detail.status!=='completed'||detail.output_unavailable||!detail.artifact) throw new Error('Artifact unavailable.');
        const artifact=detail.artifact;
        const path=artifactPath(runId,artifact);
        const blob:Blob=await api(path,{signal:AbortSignal.timeout(30000)},'blob');
        await verifyBlob(blob,artifact);
        const url=URL.createObjectURL(blob);
        try {const link=document.createElement('a');link.href=url;link.download=artifact.filename;document.body.appendChild(link);try{link.click();}finally{link.remove();}} finally {setTimeout(()=>URL.revokeObjectURL(url),30000);}
        setDownloadNote('Downloaded bytes match the published SHA-256 and size.');
    });
    const create = () => mutate(async()=>{
        const item: Workflow = await api(root+'definitions/',post({name:name.trim(),definition:spec()}));
        setSelected(item.id);setVersion(1);setName('');await refresh(runId);
    });
    const revise = () => mutate(async()=>{
        const item: Version = await api(root+'definitions/'+selected+'/versions/',post(spec()));setVersion(item.number);await refresh(runId);
    });
    const publish = () => mutate(async()=>{await api(root+'definitions/'+selected+'/versions/'+version+'/publish/',post({}));await refresh(runId);});
    const blocked=offline||!workflowCapacity||workflowCapacity.full||workflowCapacity.history_full||!!retryAt;
    const start = () => mutate(async()=>{
        if(blocked)return;
        setDownloadNote('');
        const document_ids=documentScope(ids,v?.definition.schema??1);
        const body={workflow_id:selected,version,inputs:{question:question.trim(),document_ids}};
        const fingerprint=JSON.stringify(body);
        if(pending.current?.fingerprint!==fingerprint) pending.current={fingerprint,id:crypto.randomUUID()};
        let item:Run;
        try{item=await api(root+'runs/',post({...body,request_id:pending.current.id}));}
        catch(e){
            if(!(e instanceof Error && (e.message.startsWith('429')||'retryAfterMs' in e)))throw e;
            const wait=Number((e as {retryAfterMs?:number}).retryAfterMs);
            setRetryAt(Date.now()+Math.max(3000,Number.isFinite(wait)?wait:0));
            pollingActive.current=true;
            try{await refresh(runId);}catch{setOffline(true);}
            return;
        }
        pending.current=null;
        watched.current.add(item.id);
        pollingActive.current=true;
        setNotice('');
        setDetail(item);
        setRuns(old=>[item,...old.filter(j=>j.id!==item.id)]);
        if(item.id===runId)await refresh(item.id);
        else setRunId(item.id);
    });
    const action = (path: string,body:unknown) => mutate(async()=>{await api(root+'runs/'+runId+'/'+path,post(body));await refresh(runId);});
    return <section className="workflow-studio">
        <h2>{ragText("Automation")}</h2><p>{ragText("Build, publish and run reusable workflows. Published versions cannot be edited.")}</p>
        {error&&<p className="error" role="alert">{error}</p>}
        <div className="workflow-panels">
          <article><h3>{ragText("Workflow definitions")}</h3>
            <label>{ragText("Workflow type")}<select value={schema} disabled={busy} onChange={e=>{const n=Number(e.target.value);setSchema(n);setTools(n===4?[{name:'calculator',transport:'native',expression:''}]:[]);}}>{[1,2,3,4,5].map((n,i)=><option key={n} value={n}>{ragDisplay(['Basic research','Custom AI framework','Configurable research','Approved tools','Document export'][i])}</option>)}</select></label>
            {schema>1&&<><label>{ragText("Framework")}<select value={engine} disabled={busy} onChange={e=>setEngine(e.target.value as Engine)}>{engines.map(e=><option key={e}>{e}</option>)}</select></label><p>{ragText("Provider: Local Ollama. Langflow is not an enterprise synthesis engine.")}</p></>}
            {schema<=2?<label>{ragText("Template")}<select value={template} onChange={e=>setTemplate(e.target.value)} disabled={busy}>{Object.keys(templates).map(t=><option key={t} value={t}>{ragDisplay(t)}</option>)}</select></label>:<>
                <label className="workflow-check"><input type="checkbox" checked={schema>=4||approval} disabled={busy||schema>=4} onChange={e=>setApproval(e.target.checked)}/>{ragText("Human approval")} {schema>=4?ragText("(required)"):''}</label>
                <label className="workflow-check"><input type="checkbox" checked={evaluate} disabled={busy} onChange={e=>setEvaluate(e.target.checked)}/>{ragText("Literal citation evaluation")}</label>
                {schema>=4&&<fieldset disabled={busy}><legend>{ragText("Governed read-only tools (max 3)")}</legend>{tools.map((t,i)=><div className="workflow-tool" key={i}><label>{ragText("Tool")} {i+1}<select value={t.name} onChange={e=>updateTool(i,{name:e.target.value as ToolConfig['name'],transport:'native'})}>{['calculator','knowledge_search','document_metadata'].map(n=><option key={n}>{n}</option>)}</select></label>{t.name==='calculator'&&<><label>{ragText("Transport")}<select value={t.transport} onChange={e=>updateTool(i,{transport:e.target.value as ToolConfig['transport']})}><option>native</option><option>mcp</option></select></label><label>{ragText("Arithmetic expression")}<input maxLength={200} value={t.expression} onChange={e=>updateTool(i,{expression:e.target.value})}/></label></>}<button onClick={()=>setTools(old=>old.filter((_,j)=>j!==i))} disabled={schema===4&&tools.length===1}>{ragText("Remove tool")}</button></div>)}<button disabled={tools.length>=3} onClick={()=>setTools(old=>[...old,{name:'calculator',transport:'native',expression:''}])}>{ragText("Add tool")}</button></fieldset>}
                {schema===5&&<label>{ragText("Export format")}<select value={format} disabled={busy} onChange={e=>setFormat(e.target.value as Format)}>{Object.entries(formats).map(([f,ext])=><option key={f} value={f}>{f} (.{ext})</option>)}</select></label>}
            </>}
            <h4>{ragText("Workflow steps")}</h4>{preview?<ol className="rag-flow-steps">{preview.steps.map((s,i)=><li key={i}>{ragDisplay(describe(s))}</li>)}</ol>:<p>{ragText("Complete the required draft configuration.")}</p>}
            <label>{ragText("New workflow name")}<input maxLength={100} value={name} onChange={e=>setName(e.target.value)}/></label>
            <button disabled={busy||!name.trim()||!preview} onClick={create}>{ragText("Create draft")}</button>
            <label>{ragText("Workflow")}<select value={selected} disabled={busy} onChange={e=>{setSelected(e.target.value);setVersion(workflows.find(x=>x.id===e.target.value)?.versions[0]?.number??0);}}><option value="">{ragText("Select a workflow")}</option>{workflows.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
            <label>{ragText("Version")}<select value={version} disabled={busy||!w} onChange={e=>setVersion(Number(e.target.value))}><option value={0}>{ragText("Select version")}</option>{w?.versions.map(x=><option key={x.number} value={x.number}>v{x.number} — {x.published?ragText("Published"):ragText("Draft")}</option>)}</select></label>
            {v&&<><h4>{ragText("Selected version")}</h4><ol>{v.definition.steps.map((s,i)=><li key={i}>{ragDisplay(describe(s))}</li>)}</ol>{v.definition.schema===2&&<p>{v.definition.engine} / {v.definition.provider}</p>}</>}
            <div className="workflow-actions"><button disabled={busy||!w||!preview} onClick={revise}>{ragText("Create new version")}</button><button disabled={busy||!v||v.published} onClick={publish}>{ragText("Publish selected")}</button></div>
          </article>
          <article><h3>{ragText("Start a run")}</h3><label>{ragText("Question")}<textarea rows={4} maxLength={1000} value={question} onChange={e=>setQuestion(e.target.value)}/></label>
            <label>{(v?.definition.schema??1)>=3?ragText("Required document IDs"):ragText("Optional document IDs")} {ragText("(comma-separated)")}<input value={ids} onChange={e=>setIds(e.target.value)} placeholder={(v?.definition.schema??1)>=3?ragDisplay('1–20 authorized document IDs'):ragDisplay('Blank = all my ready documents')}/></label>
                <div role="status" aria-live="polite">
                    {offline&&<p>{ragText("Status update failed. Retrying automatically.")}</p>}
                    {workflowCapacity?.history_full?<p>{ragText("Workflow history full. Remove an unused finished run.")}</p>:
                     workflowCapacity?.full?<p>{ragText("Queue full. Waiting for a free slot.")}</p>:
                     !!retryAt&&<p>{ragText("Request limit reached. Please wait.")}</p>}
                    {notice&&<p>{ragText("Workflow completed")} · {notice.slice(0,8)}</p>}
                </div>
                {detail&&detail.id===runId&&active(detail)&&<div>
                    {ragDisplay(detail.status)} · {detail.cursor}/{detail.steps.length}
                    <progress aria-label={ragText("Workflow progress")} style={{display:'block',width:'100%'}} max={Math.max(1,detail.steps.length)} value={detail.cursor}/>
                </div>}
            <button className="primary" disabled={busy||blocked||!v?.published||question.trim().length<2||((v?.definition.schema??1)>=3&&!ids.trim())} onClick={start}>{ragText("Start local workflow")}</button>
            <h3>{ragText("Run history")}</h3><button disabled={busy} onClick={()=>mutate(()=>refresh(runId))}>{ragText("Refresh")}</button>
            <label>{ragText("Run")}<select value={runId} disabled={busy} onChange={e=>{revision.current++;setDetail(null);setDownloadNote('');setRunId(e.target.value);}}><option value="">{ragText("Select run")}</option>{runs.map(r=><option key={r.id} value={r.id}>{r.created_at.slice(0,19)} · {ragDisplay(r.status)} · {r.id.slice(0,8)}</option>)}</select></label>
          </article>
        </div>
        {detail&&detail.id===runId&&<article className="workflow-detail"><h3>{ragText("Run detail")}</h3><p>{ragDisplay(detail.status)} · {detail.cursor}/{detail.steps.length} {ragText("steps · v")}{detail.version}</p>{detail.steps.length > 0 && <progress className="rag-workflow-progress" aria-label={ragText("Recorded workflow step progress")} value={Math.max(0,Math.min(detail.cursor,detail.steps.length))} max={detail.steps.length}/>}<p>{detail.question}</p>
            <ol>{(detail.configurable_steps??detail.steps).map((s,i)=><li key={i}>{i<detail.cursor?ragText("Done: "):i===detail.cursor?ragText("Current: "):''}{ragDisplay(describe(s))}</li>)}</ol>
            {detail.error_code&&<p role="status">{runError(detail.error_code)}</p>}
            {detail.approval&&<div><p>{ragText("Review the local synthesis, tools and export target shown below when applicable. No external actions are authorized. Expires")} {detail.approval.expires_at}.</p>{detail.approval.target!==undefined&&<pre>{JSON.stringify(detail.approval.target,null,2)}</pre>}<button disabled={busy||((detail.schema??1)>=4&&!detail.approval.target)} onClick={()=>action('approvals/'+detail.approval!.id+'/',{decision:'approve'})}>{ragText("Approve")}</button> <button disabled={busy} onClick={()=>action('approvals/'+detail.approval!.id+'/',{decision:'reject'})}>{ragText("Reject")}</button></div>}
            {active(detail)&&<button disabled={busy||detail.cancel_requested} onClick={()=>action('cancel/',{})}>{detail.cancel_requested?ragText("Cancellation requested"):ragText("Cancel run")}</button>}
            {!active(detail)&&<button disabled={busy} onClick={()=>mutate(async()=>{await api(root+'runs/'+runId+'/',{method:'DELETE'});setRunId('');setDetail(null);await refresh('');})}>{ragText("Delete run")}</button>}
            {detail.output_unavailable&&<p>{ragText("Output withheld because source authorization or evidence changed.")}</p>}
            {!detail.output_unavailable&&detail.answer&&<><h4>{ragText("Grounded output")}</h4><pre>{detail.answer}</pre><h4>{ragText("Sources")}</h4><ul>{detail.sources?.map(s=><li key={s.citation_id}>[{s.citation_id}] {s.filename} {ragText("· document")} {s.document_id}{ragText(", chunk")} {s.chunk_index}{s.page!==null?`, page ${s.page}`:''}</li>)}</ul></>}
            {!detail.output_unavailable&&detail.evaluation&&Object.keys(detail.evaluation).length>0&&<><h4>{ragText("Literal evaluation (not semantic correctness)")}</h4><pre>{JSON.stringify(detail.evaluation,null,2)}</pre></>}
            {!detail.output_unavailable&&detail.provenance&&Object.keys(detail.provenance).length>0&&<><h4>{ragText("Grounding provenance")}</h4><pre>{JSON.stringify(detail.provenance,null,2)}</pre></>}
            {!detail.output_unavailable&&!!detail.tool_results?.length&&<><h4>{ragText("Governed tool results (not document citations)")}</h4><pre>{JSON.stringify(detail.tool_results,null,2)}</pre></>}
            {detail.status==='completed'&&!detail.output_unavailable&&detail.artifact&&<div className="workflow-export"><h4>{ragText("Published artifact")}</h4><p>{detail.artifact.filename} · {detail.artifact.byte_size} {ragText("bytes")}</p><p>SHA-256: <code>{detail.artifact.sha256}</code></p><button disabled={busy} onClick={download}>{ragText("Verify and download")}</button><p role="status">{downloadNote}</p></div>}
            <h4>{ragText("Execution events")}</h4><ul>{detail.events?.map((e,i)=><li key={i}>{ragDisplay(e.status)}{e.step?` · ${ragDisplay(labels[e.step])}`:''}{e.duration_ms!==undefined?` · ${e.duration_ms} ms`:''}{e.generation_calls!==undefined?` · generation calls ${e.generation_calls}`:''}</li>)}</ul>
        </article>}
        <ToolPanel api={api}/>
    </section>;
}
