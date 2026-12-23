import { ragText } from './../../ragLanguage';
import { useEffect, useRef, useState } from 'react';
import type { Workspace } from '../../hooks/useWorkspace';
import { buildComparisonRequest, metadataFields, parseComparisonResponse, profiles, profileLabels } from '../../services/retrievalComparison';
import type { ComparisonResponse, FilterDraft, RetrievalProfile } from '../../services/retrievalComparison';
import '../../retrieval.css';
import {RetrievalQuality} from './RetrievalQuality';
import {ResearchPanel} from './ResearchPanel';
import {AiSearchPanel} from './AiSearchPanel';

export function RetrievalLab({workspace}: {workspace: Workspace}) {
    const [question,setQuestion]=useState('');
    const [chosen,setChosen]=useState<RetrievalProfile[]>([...profiles]);
    const [reverse,setReverse]=useState(false);
    const [scope,setScope]=useState<'all'|'selected'>('all');
    const [ids,setIds]=useState<number[]>([]);
    const [filters,setFilters]=useState<FilterDraft>({});
    const [topK,setTopK]=useState(8);
    const [adaptive,setAdaptive]=useState(true);
    const [gap,setGap]=useState(.15);
    const [budget,setBudget]=useState(12000);
    const [answer,setAnswer]=useState('');
    const [running,setRunning]=useState(false);
    const [error,setError]=useState('');
    const [result,setResult]=useState<ComparisonResponse|null>(null);
    const active=useRef<AbortController|null>(null);
    useEffect(()=>()=>{active.current?.abort();active.current=null;},[]);
    const ready=workspace.docs.filter(d=>d.status==='ready');
    async function run() {
        if(active.current)return;
        setError('');setResult(null);
        let request;
        try {
            request=buildComparisonRequest({question,profiles:reverse?[...chosen].reverse():[...chosen],
                document_ids:scope==='all'?null:ids,filters,top_k:topK,adaptive,score_gap:gap,max_chars:budget,answer});
        } catch(e) {setError(e instanceof Error?e.message:String(e));return;}
        const controller=new AbortController();active.current=controller;setRunning(true);
        try {
            const raw=await workspace.api('/api/knowledge/retrieval-comparison/',{
                method:'POST', headers:{'Content-Type':'application/json'},body:JSON.stringify(request),signal:controller.signal});
            if(active.current===controller&&!controller.signal.aborted)setResult(parseComparisonResponse(raw,request));
        } catch(e) {
            if(active.current===controller&&!controller.signal.aborted)setError(e instanceof Error?e.message:String(e));
        } finally {
            if(active.current===controller){active.current=null;setRunning(false);}
        }
    }
    const toggle=(profile:RetrievalProfile)=>setChosen(prev=>profiles.filter(p=>p===profile?!prev.includes(p):prev.includes(p)));
    return <section className="retrieval-lab">
        <h2>{ragText("AI Retrieval Lab")}</h2>
        <p className="muted">{ragText("Compare semantic-only, Advanced and Deep retrieval against the same authorized documents. Local Ollama embeddings · Custom Python · sequential · no answer generation or paid API calls.")}</p>
        <form onSubmit={e=>{e.preventDefault();void run();}}>
            <fieldset disabled={running}>
                <legend>{ragText("Comparison configuration")}</legend>
                <label className="retrieval-field">{ragText("Question")}<textarea required minLength={2} maxLength={1000} rows={3} value={question} onChange={e=>setQuestion(e.target.value)}/></label>
                <div className="retrieval-profiles">{profiles.map(p=><label key={p}><input type="checkbox" checked={chosen.includes(p)} onChange={()=>toggle(p)}/> {ragText(profileLabels[p])}<small>{p==='standard'?ragText("Semantic-only baseline"):p==='advanced'?ragText("Hybrid, rerank, compression"):ragText("Advanced + query planning")}</small></label>)}</div>
                <label className="retrieval-check"><input type="checkbox" checked={reverse} onChange={e=>setReverse(e.target.checked)}/> {ragText("Reverse execution order (reduce warm-up bias)")}</label>
                <div className="retrieval-grid">
                    <label className="retrieval-field">{ragText("Maximum Top-K")} <input type="number" min={2} max={8} value={Number.isFinite(topK)?topK:''} onChange={e=>setTopK(e.target.valueAsNumber)}/></label>
                    <label className="retrieval-field">{ragText("Compression budget (characters)")}<input type="number" min={1} max={12000} value={Number.isFinite(budget)?budget:''} onChange={e=>setBudget(e.target.valueAsNumber)}/></label>
                    <label className="retrieval-field">{ragText("Adaptive score gap")}<input type="number" min={.01} max={1} step={.01} value={Number.isFinite(gap)?gap:''} onChange={e=>setGap(e.target.valueAsNumber)}/></label>
                    <label className="retrieval-check"><input type="checkbox" checked={adaptive} onChange={e=>setAdaptive(e.target.checked)}/> {ragText("Adaptive Top-K (Advanced / Deep)")}</label>
                </div>
                <p className="muted">{ragText("Standard uses the same maximum K and metadata scope but does not compress or adapt. Score types are not comparable across profiles.")}</p>
                <label className="retrieval-field">{ragText("Document scope")}<select value={scope} onChange={e=>setScope(e.target.value as 'all'|'selected')}><option value="all">{ragText("All authorized, compatible ready documents")}</option><option value="selected">{ragText("Selected documents only")}</option></select></label>
                {scope==='selected'&&<label className="retrieval-field">{ragText("Choose documents (Ctrl / Shift to select multiple)")}<select multiple size={Math.min(6,Math.max(2,ready.length))} value={ids.map(String)} onChange={e=>setIds(Array.from(e.target.selectedOptions,o=>Number(o.value)))}>{ready.map(d=><option key={d.id} value={d.id}>{d.filename} · {d.embedding_model}</option>)}</select></label>}
                <details><summary>{ragText("Metadata filters (all profiles)")}</summary><div className="retrieval-grid">{metadataFields.map(f=><label key={f.key} className="retrieval-field">{ragText(f.label)}{'values' in f?<select value={filters[f.key]??''} onChange={e=>setFilters(prev=>({...prev,[f.key]:e.target.value}))}><option value="">{ragText("Any")}</option>{f.values.map(v=><option key={v} value={v}>{v}</option>)}</select>:<input type={'numeric' in f?'number':'text'} min={'numeric' in f?1:undefined} max={'numeric' in f?2147483647:undefined} maxLength={'limit' in f?f.limit:undefined} value={filters[f.key]??''} onChange={e=>setFilters(prev=>({...prev,[f.key]:e.target.value}))}/>}</label>)}</div><button type="button" onClick={()=>setFilters({})}>{ragText("Clear filters")}</button></details>
                <details><summary>{ragText("Optional manual grounding check")}</summary><label className="retrieval-field">{ragText("Answer with citations")}<textarea rows={3} maxLength={16000} value={answer} onChange={e=>setAnswer(e.target.value)} placeholder={ragText("Verbatim evidence sentence. [1]")}/></label><p className="muted">{ragText("Checks supplied text only against each advanced profile's own citation registry. Citation numbers may refer to different chunks. No model is called; literal matching is not factual verification.")}</p></details>
                <button type="submit" className="primary" disabled={!chosen.length||running}>{running?ragText("Retrieving sequentially…"):ragText("Run retrieval comparison")}</button>
            </fieldset>
        </form>
        <ResearchPanel workspace={workspace}/>
        <AiSearchPanel workspace={workspace}/>
        {running&&<p role="status">{ragText("Retrieval is running. Complex queries may require multiple local embedding requests.")}</p>}
        {error&&<p className="error" role="alert">{error}</p>}
        {result&&<div className="retrieval-results" aria-live="polite">
            <h3>{ragText("Measured results")}</h3><p className="muted">{result.provider} · {result.embedding_model} · {result.execution} {ragText("· retrieval only")}</p>
            <p><strong>{ragText("Question:")}</strong> {result.question}</p>
            <p className="muted">{ragText("Scope:")} {result.settings.document_ids===null?ragText("Owner-wide"):`${result.settings.document_ids.length} selected documents`} · K={result.settings.top_k} {ragText("· advanced budget")} {result.settings.max_chars.toLocaleString()} {ragText("chars")}</p>
            <div className="retrieval-table"><table><thead><tr><th scope="col">{ragText("Metric")}</th>{result.results.map(r=><th scope="col" key={r.profile}>{ragText(profileLabels[r.profile])}</th>)}</tr></thead><tbody>
                {[
                    ['Planned queries', (r:ComparisonResponse['results'][number])=>r.planned_queries.length],
                    ['Unique candidates', (r:ComparisonResponse['results'][number])=>r.candidate_count??'—'],
                    ['Selected passages', (r:ComparisonResponse['results'][number])=>r.selected_count],
                    ['Retained passages', (r:ComparisonResponse['results'][number])=>r.retained_count],
                    ['Original chars', (r:ComparisonResponse['results'][number])=>r.original_chars.toLocaleString()],
                    ['Context chars', (r:ComparisonResponse['results'][number])=>r.context_chars.toLocaleString()],
                    ['Retrieval time (ms)', (r:ComparisonResponse['results'][number])=>r.retrieval_ms.toFixed(2)],
                    ['Lexical evidence check', (r:ComparisonResponse['results'][number])=>r.lexical_sufficient == null ? 'Not checked' : r.lexical_sufficient ? 'Terms covered' : 'Insufficient'],
                    ['Grounding check', (r:ComparisonResponse['results'][number])=>r.grounding?.status??'Not checked'],
                ].map(([label, read])=><tr key={ragText(String(label))}><th scope="row">{ragText(String(label))}</th>{result.results.map(r=><td key={r.profile}>{(read as (r:ComparisonResponse['results'][number])=>string|number)(r)}</td>)}</tr>)}
            </tbody></table></div>
            <p className="muted">{ragText("Timings are single-run server measurements, affected by model warm-up and concurrent activity. No quality winner is inferred. Lexical evidence checks require content-term coverage; this is not semantic verification.")}</p>
            <RetrievalQuality result={result}/>
            <h4>{ragText("Context characters")}</h4>{result.results.map(r=><div key={r.profile} className="retrieval-bar"><span>{ragText(profileLabels[r.profile])}</span><div><i style={{width:`${r.context_chars/Math.max(1,...result.results.map(x=>x.context_chars))*100}%`}}/></div><span>{r.context_chars.toLocaleString()}</span></div>)}
            {result.results.map(r=><article key={r.profile} className="retrieval-evidence"><h3>{ragText(profileLabels[r.profile])} {ragText("evidence (")}{r.retained_count})</h3>
                <details><summary>{ragText("Query and selection diagnostics")}</summary><ol>{r.planned_queries.map((q,i)=><li key={i}>{q}</li>)}</ol>{r.query_diagnostics.map(d=><p key={d.query_index}>{ragText("Query")} {d.query_index}{ragText(": semantic")} {d.semantic_count} {ragText("· keyword")} {d.keyword_count} {ragText("· union")} {d.candidate_count}</p>)}{r.adaptive_selection&&<p>{ragText("Adaptive:")} {r.adaptive_selection.complexity} {ragText("· target")} {r.adaptive_selection.target_k} {ragText("· selected")} {r.adaptive_selection.selected_k} · {r.adaptive_selection.reason}</p>}<p>{ragText("Omitted during compression:")} {r.omitted_count}</p></details>
                {r.abstention&&<p role="status">{r.abstention}</p>}
                {r.grounding&&<p>{ragText("Literal grounding:")} {r.grounding.status}{typeof r.grounding.literal_match_count==='number'?` · ${r.grounding.literal_match_count}/${r.grounding.claim_count} matching lines`:''}{r.grounding.invalid_citations.length?` · Invalid citations: ${r.grounding.invalid_citations.join(', ')}`:''}</p>}
                {!r.evidence.length&&<p className="muted">{ragText("No retained evidence.")}</p>}
                {r.evidence.map(e=><details key={e.chunk_id}><summary>{e.citation_id!==null?`[${e.citation_id}] `:''}{e.filename} {ragText("· chunk")} {e.chunk_index}{e.page!==null?` · page ${e.page}`:''}</summary><p className="muted">{r.score_kind}: {e.score.toFixed(4)} {ragText("· document")} {e.document_id} {ragText("· chunk ID")} {e.chunk_id}</p>{Object.entries(e.source).length>0&&<p className="muted">{Object.entries(e.source).map(([k,v])=>`${k}: ${v}`).join(' · ')}</p>}{e.source_spans.length>0&&<p className="muted">{ragText("Source character offsets:")} {e.source_spans.map(s=>`${s.start}–${s.end}`).join(', ')}</p>}<pre>{e.text}</pre></details>)}
            </article>)}
        </div>}
    </section>;
}
