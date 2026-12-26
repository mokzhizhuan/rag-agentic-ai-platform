import { runError } from '../shared/runErrors';
import { ragText } from './../../ragLanguage';
import { useCallback, useEffect, useRef, useState } from 'react';
import type { Api } from '../../services/api';
import './qualityStudio.css';
import { startVisiblePoll } from '../../services/requestPolling';

type Dataset = {id:string;series_id:string;number:number;name:string;cases:unknown[];digest:string};
type Metric = {name:string;status:string;score:number|null;profile:string};
type Result = {case_id:string;engine:string;status:string;model:string;capture_ms:number;total_ms:number;
    checks:{status:string;response_type:string;checks:Record<string,boolean>;source_count:number;generation_performed:boolean;missing_expected_indices:number[];forbidden_hit_indices:number[];invalid_citations:number};semantic:Metric[];measurements:Record<string,number|null>};
type Job = {id:string;dataset_id:string;baseline_id:string|null;status:string;cursor:number;total:number;cancel_requested:boolean;
    created_at:string;error_code:string;configuration:{engines:string[];semantic:boolean;[k:string]:unknown};gate_status:string|null;
    results?:Result[];gate?:Record<string,unknown>;next_item?:{case_id:string;engine:string}|null};
type ReviewRun = {id:string;status:string;created_at:string};
const engines=['custom','langchain','langgraph','llamaindex','langflow'];
const root='/api/evaluation/quality/';
const active=(j:Job)=>['queued','running'].includes(j.status);
const post=(body:unknown):RequestInit=>({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
const example=JSON.stringify([{case_id:'bluebird-database',category:'normal',question:'Which database does Project Bluebird use?',reference:'Project Bluebird uses PostgreSQL.',document_ids:[15],expected_behavior:'answer',expected_phrases:['PostgreSQL'],forbidden_phrases:['MongoDB'],require_citations:true}],null,2);
const metricNames=['context_precision','context_recall','faithfulness','factual_correctness','answer_relevancy'];
const fmt=(n:number|null|undefined)=>typeof n==='number'&&Number.isFinite(n)?n.toFixed(3):'—';

export function QualityStudio({api}:{api:Api}) {
    const [datasets,setDatasets]=useState<Dataset[]>([]),[jobs,setJobs]=useState<Job[]>([]),[detail,setDetail]=useState<Job|null>(null);
    const [datasetId,setDatasetId]=useState(''),[jobId,setJobId]=useState(''),[baseline,setBaseline]=useState('');
    const [name,setName]=useState(''),[draft,setDraft]=useState(example),[selectedEngines,setSelectedEngines]=useState(['custom']);
    const [semantic,setSemantic]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
    const [reviewKind,setReviewKind]=useState<'workflow'|'agent'>('workflow'),[reviewId,setReviewId]=useState('');
    const [reviewRuns,setReviewRuns]=useState<ReviewRun[]>([]),[review,setReview]=useState<Record<string,unknown>|null>(null);
    const revision=useRef(0),working=useRef(false),pending=useRef<{fingerprint:string;id:string}|null>(null);
    const pollingActive=useRef(false);
    const [liveCapacity,setCapacity]=useState<{full:boolean;history_full:boolean}|null>(null);
    const [offline,setOffline]=useState(false);
    const [retryAt,setRetryAt]=useState(0);
    const [notice,setNotice]=useState('');
    const watched=useRef(new Set<string>());
    useEffect(()=>{
        if(!retryAt)return;
        const timer=setTimeout(()=>setRetryAt(0),Math.max(0,retryAt-Date.now()));
        return ()=>clearTimeout(timer);
    },[retryAt]);
    const refresh=useCallback(async (id:string,signal?:AbortSignal,includeDatasets=true)=>{
        const rev=++revision.current;
        const [d,h,item]=await Promise.all([includeDatasets?api(root+'datasets/',{signal}):Promise.resolve(null),api(root+'jobs/?capacity=1',{signal}),id?api(root+'jobs/'+id+'/',{signal}):Promise.resolve(null)]);
        if(signal?.aborted||rev!==revision.current)return;
        const rows:Job[]=h.jobs;
        const cap=h.capacity??{full:rows.filter(active).length>=2,history_full:rows.length>=100};
        setCapacity(cap);
        setOffline(false);
        pollingActive.current=cap.full||rows.some(active)||!!(item&&active(item));
        for(const j of rows){
            if(active(j)) watched.current.add(j.id);
            else if(watched.current.delete(j.id)&&j.status==='completed') setNotice(j.id);
        }
        if(d)setDatasets(d.datasets);setJobs(h.jobs);setDetail(item);
    },[api]);
    useEffect(()=>{
        const controller=new AbortController();let first=true;
        const stop=startVisiblePoll({read:async()=>{await refresh(jobId,controller.signal,first);first=false;},active:()=>pollingActive.current,busy:()=>working.current,activeMs:3000,onError:()=>{if(!controller.signal.aborted)setOffline(true);}});
        return()=>{stop();controller.abort();revision.current++;};
    },[refresh,jobId]);
    const mutate=async(fn:()=>Promise<void>)=>{
        if(working.current)return;working.current=true;revision.current++;setBusy(true);setError('');
        try{await fn();}catch(e){setError(e instanceof Error?e.message:'Quality request failed.');}
        finally{working.current=false;setBusy(false);}
    };
    const selected=datasets.find(d=>d.id===datasetId);
    const load=(d:Dataset)=>{setDatasetId(d.id);setName(d.name);setDraft(JSON.stringify(d.cases,null,2));setBaseline('');};
    const publish=(next:boolean)=>mutate(async()=>{
        const cases:unknown=JSON.parse(draft);
        const item:Dataset=await api(root+'datasets/',post({name:name.trim(),cases,previous_id:next?datasetId:null}));
        load(item);await refresh(jobId);
    });
    const blocked=!liveCapacity||liveCapacity.full||liveCapacity.history_full||!!retryAt;
    const start=()=>mutate(async()=>{
        if(blocked)return;
        const body={dataset_id:datasetId,engines:engines.filter(e=>selectedEngines.includes(e)),semantic,baseline_id:baseline||null};
        const fingerprint=JSON.stringify(body);
        if(pending.current?.fingerprint!==fingerprint)pending.current={fingerprint,id:crypto.randomUUID()};
        let item:Job;
        try{item=await api(root+'jobs/',post({...body,request_id:pending.current.id}));}
        catch(e){
            if(!(e instanceof Error && (e.message.startsWith('429')||'retryAfterMs' in e)))throw e;
            const wait=Number((e as {retryAfterMs?:number}).retryAfterMs);
            setRetryAt(Date.now()+Math.max(3000,Number.isFinite(wait)?wait:0));
            pollingActive.current=true;
            try{await refresh(jobId,undefined,false);}catch{setOffline(true);}
            return;
        }
        pending.current=null;
        watched.current.add(item.id);
        pollingActive.current=true;
        setNotice('');
        setDetail(item);
        setJobs(old=>[item,...old.filter(j=>j.id!==item.id)]);
        if(item.id===jobId)await refresh(item.id);
        else setJobId(item.id);
    });
    const selectJob=(id:string)=>{revision.current++;setDetail(null);setJobId(id);};
    const loadReviews=(kind:'workflow'|'agent')=>mutate(async()=>{
        setReviewKind(kind);setReviewId('');setReview(null);setReviewRuns([]);
        const data=await api(kind==='workflow'?'/api/workflows/runs/':'/api/chat/agent-runs/');
        setReviewRuns(data.runs.map((r:ReviewRun)=>({id:r.id,status:r.status,created_at:r.created_at})));
    });
    const eligible=jobs.filter(j=>j.status==='completed'&&j.gate_status==='pass'&&j.dataset_id===datasetId&&j.configuration.semantic===semantic&&
        JSON.stringify(j.configuration.engines)===JSON.stringify(engines.filter(e=>selectedEngines.includes(e))));
    return <article className="evaluation-card quality-studio">
        <h3>{ragText("AI Quality Engineering")}</h3>
        <p>{ragText("Local Ollama · Published dataset versions · Explicit document scopes · One background item at a time.")}</p>
        <p className="evaluation-muted">{ragText("Deterministic checks measure expected phrases, refusal behaviour and numeric citation validity, not truth. Optional native RAGAS scores are experimental and separate from historical calibrated metrics.")}</p>
        {error&&<p className="evaluation-error" role="alert">{error}</p>}
        <div className="quality-grid">
            <section><h4>{ragText("Evaluation datasets")}</h4>
                <label>{ragText("Published version")}<select disabled={busy} value={datasetId} onChange={e=>{const d=datasets.find(x=>x.id===e.target.value);if(d)load(d);else{setDatasetId('');setBaseline('');}}}>
                    <option value="">{ragText("Select a dataset")}</option>{datasets.filter(d=>!d.id.startsWith('a2792225')).map(d=><option key={d.id} value={d.id}>{d.name} · v{d.number} · {d.id.slice(0,8)}</option>)}
                </select></label>
                <label>{ragText("Dataset name")}<input maxLength={100} value={name} onChange={e=>setName(e.target.value)} disabled={busy}/></label>
                <label>{ragText("Cases (JSON, 1–10)")}<textarea rows={15} maxLength={50000} spellCheck={false} value={draft} onChange={e=>setDraft(e.target.value)} disabled={busy}/></label>
                <p className="evaluation-muted">{ragText("Replace example document ID 15 with your own ready document ID. For an unanswerable case use expected_behavior “abstain”, empty reference and expected_phrases, and require_citations false. Categories: normal, unanswerable, injection, conflicting.")}</p>
                <div className="quality-actions"><button disabled={busy||!name.trim()} onClick={()=>publish(false)}>{ragText("Publish new dataset")}</button><button disabled={busy||!selected||name!==selected.name} onClick={()=>publish(true)}>{ragText("Publish next version")}</button></div>
                {selected&&<p className="evaluation-muted">{ragText("Selected immutable v")}{selected.number} · {selected.cases.length} {ragText("cases ·")} {selected.digest.slice(0,12)}…</p>}
            </section>
            <section><h4>{ragText("Start evaluation")}</h4>
                <p>{selected?`${selected.name} v${selected.number}`:ragText("Select a published dataset first")}</p>
                <fieldset><legend>{ragText("Frameworks")}</legend>{engines.map(e=><label className="quality-checkbox" key={e}><input type="checkbox" disabled={busy} checked={selectedEngines.includes(e)} onChange={v=>{setSelectedEngines(old=>v.target.checked?[...old,e]:old.filter(x=>x!==e));setBaseline('');}}/>{ragText(String(e ?? ""))}</label>)}</fieldset>
                <label className="quality-checkbox"><input type="checkbox" disabled={busy} checked={semantic} onChange={e=>{setSemantic(e.target.checked);setBaseline('');}}/>{ragText("Experimental native RAGAS (five metrics, slower)")}</label>
                <label>{ragText("Approved comparison reference (optional)")}<select disabled={busy} value={baseline} onChange={e=>setBaseline(e.target.value)}><option value="">{ragText("No baseline")}</option>{eligible.map(j=><option key={j.id} value={j.id}>{j.created_at.slice(0,19)} · {j.id.slice(0,8)}</option>)}</select></label>
                <p className="evaluation-muted">{ragText("Selected baseline must match dataset version, corpus fingerprint and configured models/settings. Langflow model is a configured label, not attestation.")}</p>
                <div role="status" aria-live="polite">
                    {offline&&<p>{ragText("Status update failed. Retrying automatically.")}</p>}
                    {liveCapacity?.history_full?<p>{ragText("Evaluation history full. Remove an unused finished job.")}</p>:
                     liveCapacity?.full?<p>{ragText("Queue full. Waiting for a free slot.")}</p>:
                     !!retryAt&&<p>{ragText("Request limit reached. Please wait.")}</p>}
                    {notice&&<p>{ragText("Evaluation completed")} · {notice.slice(0,8)}</p>}
                </div>
                {detail&&detail.id===jobId&&active(detail)&&<div>
                    {ragText(detail.status)} · {detail.cursor}/{detail.total}
                    <progress aria-label={ragText("Evaluation progress")} style={{display:'block',width:'100%'}} max={Math.max(1,detail.total)} value={detail.cursor}/>
                </div>}
                <button className="primary" disabled={busy||blocked||!datasetId||!selectedEngines.length} onClick={start}>{ragText("Queue")} {selected?selected.cases.length*selectedEngines.length:0} {ragText("evaluation items")}</button>
                <h4>{ragText("Job history")}</h4><button disabled={busy} onClick={()=>mutate(()=>refresh(jobId))}>{ragText("Refresh")}</button>
                <label>{ragText("Job")}<select disabled={busy} value={jobId} onChange={e=>selectJob(e.target.value)}><option value="">{ragText("Select a job")}</option>{jobs.map(j=><option key={j.id} value={j.id}>{j.created_at.slice(0,19)} · {j.status} · {j.cursor}/{j.total} · {j.id.slice(0,8)}</option>)}</select></label>
            </section>
        </div>
        {detail&&detail.id===jobId&&<section className="quality-result">
            <h4>{ragText("Job detail")}</h4><p>{ragText(String(detail.status ?? ""))} · {detail.cursor}/{detail.total} {ragText("items · Quality gate:")} <strong>{detail.gate_status??'pending'}</strong></p>
            <progress max={Math.max(1,detail.total)} value={detail.cursor}/>
            {detail.error_code&&<p role="status">{runError(detail.error_code)}{detail.next_item?` · ${detail.next_item.case_id} · ${detail.next_item.engine}`:""}</p>}
            {active(detail)?<button disabled={busy||detail.cancel_requested} onClick={()=>mutate(async()=>{await api(root+'jobs/'+jobId+'/cancel/',post({}));await refresh(jobId);})}>{detail.cancel_requested?ragText("Cancellation requested"):ragText("Cancel evaluation")}</button>:
                <button disabled={busy} onClick={()=>{if(window.confirm('Delete this finished evaluation job? Baselines in use cannot be deleted.'))void mutate(async()=>{await api(root+'jobs/'+jobId+'/',{method:'DELETE'});selectJob('');await refresh('');});}}>{ragText("Delete finished job")}</button>}
            <div className="evaluation-table-wrapper"><table className="evaluation-table"><thead><tr><th>{ragText("Case")}</th><th>{ragText("Framework")}</th><th>{ragText("Checks")}</th><th>{ragText("Sources")}</th><th>{ragText("Capture ms")}</th>{detail.configuration.semantic&&metricNames.map(m=><th key={m}>{m}</th>)}</tr></thead><tbody>
                {detail.results?.map(r=><tr key={`${r.case_id}:${r.engine}`}><td>{r.case_id}</td><td>{r.engine}</td><td>{r.checks.status}</td><td>{r.checks.source_count}</td><td>{fmt(r.capture_ms)}</td>{detail.configuration.semantic&&metricNames.map(n=>{const m=r.semantic.find(x=>x.name===n);return <td key={n}>{m?.status==='success'?fmt(m.score):m?.status??'missing'}</td>;})}</tr>)}
            </tbody></table></div>
            <details><summary>{ragText("Quality gate and regression details")}</summary><pre>{JSON.stringify(detail.gate,null,2)}</pre></details>
            <details><summary>{ragText("Configuration and corpus identity")}</summary><pre>{JSON.stringify(detail.configuration,null,2)}</pre></details>
            {detail.results?.map(r=><details key={`${r.case_id}:${r.engine}:details`}><summary>{r.case_id} · {r.engine} · {r.checks.status}</summary><pre>{JSON.stringify({checks:r.checks,measurements:r.measurements,semantic:r.semantic},null,2)}</pre></details>)}
            <p className="evaluation-muted">{ragText("Raw model answers and source text are not stored by these jobs. Failed phrase indices refer to the published dataset. Cancellation is best effort during inference; uncertain items are not replayed.")}</p>
        </section>}
        <section className="quality-result"><h4>{ragText("Agent / workflow execution review")}</h4>
            <p className="evaluation-muted">{ragText("Review existing authorized runs only. This does not execute tools or bypass approvals.")}</p>
            <div className="quality-actions"><button disabled={busy} onClick={()=>loadReviews('workflow')}>{ragText("Load workflow runs")}</button><button disabled={busy} onClick={()=>loadReviews('agent')}>{ragText("Load agent runs")}</button></div>
            <label>{reviewKind} {ragText("run")}<select disabled={busy} value={reviewId} onChange={e=>{setReviewId(e.target.value);setReview(null);}}><option value="">{ragText("Select run")}</option>{reviewRuns.map(r=><option key={r.id} value={r.id}>{r.created_at.slice(0,19)} · {r.status} · {r.id.slice(0,8)}</option>)}</select></label>
            <button disabled={busy||!reviewId} onClick={()=>mutate(async()=>{setReview(await api(root+'review/'+reviewKind+'/'+reviewId+'/'));})}>{ragText("Review execution")}</button>
            {review&&<pre>{JSON.stringify(review,null,2)}</pre>}
        </section>
    </article>;
}
