import { ragText } from './../../ragLanguage';
import {useState} from 'react';
import {profileLabels} from '../../services/retrievalComparison';
import type {ComparisonResponse} from '../../services/retrievalComparison';
import {parseRelevanceLabels,scoreQuality} from '../../services/retrievalQuality';

export function RetrievalQuality({result}:{result:ComparisonResponse}) {
    const [draft,setDraft]=useState('');
    const [confirmed,setConfirmed]=useState(false);
    let labels:number[]|null=null, error='';
    try {if(confirmed)labels=parseRelevanceLabels(draft);} catch(e){error=e instanceof Error?e.message:String(e);}
    const fmt=(v:number|null)=>v===null?'N/A':v.toFixed(4);
    return <details><summary>{ragText("Retrieval quality — manual relevance labels")}</summary>
        <p className="muted">{ragText("Use exhaustive relevant chunk IDs for this question and exact scope, including relevant chunks not retrieved. An empty list means explicitly no relevant chunks. Labels are operator supplied, not validated against the corpus here. For controlled evaluation use the benchmark command.")}</p>
        <label className="retrieval-field">{ragText("Relevant chunk IDs (comma or space separated)")}<input value={draft} onChange={e=>{setDraft(e.target.value);setConfirmed(false);}} maxLength={11000} placeholder="45, 46"/></label>
        <label className="retrieval-check"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/> {ragText("I confirm these are all relevant chunk IDs in this scope.")}</label>
        {error&&<p role="alert" className="error">{error}</p>}
        {labels!==null&&<div className="retrieval-table"><table><thead><tr><th>{ragText("Profile")}</th><th>Precision@K</th><th>Recall@K</th><th>MRR@K</th><th>nDCG@K</th><th>{ragText("Empty correct")}</th></tr></thead><tbody>{result.results.map(r=>{const q=scoreQuality(r.evidence.map(e=>e.chunk_id),labels!,result.settings.top_k);return <tr key={r.profile}><th>{ragText(profileLabels[r.profile])}</th><td>{fmt(q.precision)}</td><td>{fmt(q.recall)}</td><td>{fmt(q.mrr)}</td><td>{fmt(q.ndcg)}</td><td>{q.emptyCorrect===null?'N/A':q.emptyCorrect?ragText("Yes"):ragText("No")}</td></tr>;})}</tbody></table></div>}
        <p className="muted">{ragText("Metrics score retained chunk identities, not answer correctness or excerpt completeness. Precision divides by requested K even when fewer passages are retained.")}</p>
    </details>;
}
