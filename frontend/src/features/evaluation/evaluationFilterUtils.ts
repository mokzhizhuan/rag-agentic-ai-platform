import type { EvaluationResponse, EvaluationMetricStatus } from '../../types';
import { metricNames, finite } from './evaluationMetrics';
export type Filters = { engine: string; prompt: string; caseId: string; status: string };
export const emptyFilters: Filters = {engine:'',prompt:'',caseId:'',status:''};
export const statuses: EvaluationMetricStatus[] = ['success','failed','undefined','not_applicable'];
export function filterResponses(rows: EvaluationResponse[], f: Filters) {
    return rows.filter(r => (!f.engine || r.engine===f.engine) && (!f.prompt || r.prompt_profile===f.prompt) && (!f.caseId || r.case_id===f.caseId) && (!f.status || Object.values(r.metrics).some(m=>m.status===f.status)));
}
// Pair only one observation per profile for identical case, engine and recorded settings.
export function promptPairs(rows: EvaluationResponse[]) {
    const groups = new Map<string, EvaluationResponse[]>();
    for (const r of rows) {
        if (!['original-v1','grounded-v2'].includes(r.prompt_profile)) continue;
        const key=JSON.stringify([r.case_id,r.engine,r.provider,r.generation_model,r.top_k,r.threshold,r.quality_profile,r.abstention_metrics.answerable,metricNames.map(({key})=>{const m=r.metrics[key];return m?[m.metric_profile,m.judge_model,m.embedding_model,m.strictness,m.execution_metadata.retry_policy]:null;})]);
        const group=groups.get(key)??[]; group.push(r); groups.set(key,group);
    }
    const pairs: {before:EvaluationResponse;after:EvaluationResponse}[]=[];
    let unmatched=0, ambiguous=0;
    for(const group of groups.values()) {
        const before=group.filter(r=>r.prompt_profile==='original-v1'), after=group.filter(r=>r.prompt_profile==='grounded-v2');
        if(before.length>1 || after.length>1) ambiguous+=group.length;
        else if(before.length===1 && after.length===1) pairs.push({before:before[0],after:after[0]});
        else unmatched+=group.length;
    }
    return {pairs,unmatched,ambiguous};
}
export function pairedScore(a: EvaluationResponse,b: EvaluationResponse,key: typeof metricNames[number]['key']) {
    const x=a.metrics[key], y=b.metrics[key];
    return x?.status==='success' && y?.status==='success' && finite(x.score) && finite(y.score) ? {before:x.score,after:y.score,delta:y.score-x.score} : null;
}
