import type { EvaluationResponse } from '../../types';
import { engineLabels } from './evaluationMetrics';
import { emptyFilters, statuses, type Filters } from './evaluationFilterUtils';
export function EvaluationFilters({rows,filters,onChange,shown}:{rows:EvaluationResponse[];filters:Filters;onChange:(f:Filters)=>void;shown:number}) {
    const fields: {key:keyof Filters;label:string;options:string[]}[]=[
        {key:'engine',label:'Framework',options:[...new Set(rows.map(r=>r.engine))]},
        {key:'prompt',label:'Prompt profile',options:[...new Set(rows.map(r=>r.prompt_profile))].sort()},
        {key:'caseId',label:'Benchmark case',options:[...new Set(rows.map(r=>r.case_id))].sort()},
        {key:'status',label:'Metric status',options:statuses},
    ];
    return <article className="evaluation-card"><h3>Evaluation filters</h3><div className="evaluation-filter-grid">{fields.map(({key,label,options})=><label key={key}><span>{label}</span><select value={filters[key]} onChange={e=>onChange({...filters,[key]:e.target.value})}><option value="">All</option>{options.map(v=><option key={v} value={v}>{key==='engine'?engineLabels[v as keyof typeof engineLabels]:v}</option>)}</select></label>)}</div><div className="evaluation-filter-footer"><span role="status">Showing {shown} of {rows.length} captured responses</span><button onClick={()=>onChange({...emptyFilters})}>Reset filters</button></div><p className="evaluation-muted">Metric status selects responses containing at least one matching metric; all metrics of selected responses remain visible. Summary cards and charts use selected responses.</p></article>;
}
