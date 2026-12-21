import { ragText } from './../../ragLanguage';
import type {
    EvaluationResponse,
    EvaluationEngine
} from '../../types';
import { comparisonGroups, engines, engineLabels, metricNames, metricAverage, finite, mean } from './evaluationMetrics';

function Bar({engine,value,min,max,label}: {engine: EvaluationEngine; value: number | null; min: number; max: number; label: string}) {
    const zero = (0-min)/(max-min)*100;
    const end = value === null ? zero : Math.max(0,Math.min(100,(value-min)/(max-min)*100));
    return <div className="evaluation-bar-row"><span>{engineLabels[engine]}</span><div className="evaluation-bar-track" aria-hidden="true">
        {min < 0 && <i className="evaluation-zero" style={{left:`${zero}%`}}/>}
        {value !== null && <div className={`evaluation-bar ${engine}`} style={{left:`${Math.min(zero,end)}%`,width:`${Math.abs(end-zero)}%`}}/>}
    </div><span className="evaluation-bar-value">{ragText(label)}</span></div>;
}
export function EvaluationCharts({responses, excludeProvisional = false}: {responses: EvaluationResponse[]; excludeProvisional?: boolean}) {
    return <>{comparisonGroups(responses).map(([key,group]) => {
        const first = group[0];
        const byEngine = engines.map(engine => ({engine,rows:group.filter(r => r.engine===engine)}));
        const latency = byEngine.map(({engine,rows}) => {const values=rows.map(r=>r.performance_metrics.total_ms).filter(finite).filter(v=>v>=0); return {engine,value:mean(values),count:values.length,total:rows.length};});
        const max = Math.max(1,...latency.map(r=>r.value??0));
        return <article className="evaluation-card" key={key}>
            <h3>{ragText("Framework comparison")}</h3><p className="evaluation-muted">{first.prompt_profile} · {first.provider} / {first.generation_model} {ragText("· top K")} {first.top_k} {ragText("· threshold")} {first.threshold} · {group.length} {ragText("responses")}</p>

            <div className="evaluation-chart-grid"><div><h4>{ragText("Mean semantic scores")}</h4>{metricNames.map(({key,label}) => <div className="evaluation-chart-block" key={key}><h5>{ragText(label)} <small>{key==='answer_relevancy'?ragText("−1 to 1"):ragText("0 to 1")}</small></h5>{byEngine.map(({engine,rows})=>{const m=metricAverage(rows,key,excludeProvisional);return <Bar key={engine} engine={engine} value={m.value} min={key==='answer_relevancy'?-1:0} max={1} label={`${m.value===null?'N/A':m.value.toFixed(4)} (${m.count}/${m.total})`}/>;})}</div>)}</div>
            <div><h4>{ragText("Mean generation pipeline latency")}</h4>{latency.map(r=><Bar key={r.engine} engine={r.engine} value={r.value} min={0} max={max} label={`${r.value===null?'N/A':(r.value/1000).toFixed(2)+' s'} (${r.count}/${r.total})`}/>)}<p className="evaluation-muted">{ragText("Includes measured pipelines with or without generation. Warm-up, output length and case mix affect latency.")}</p></div></div>
            <p className="evaluation-muted">{ragText("Scores average successful finite observations only.")} {excludeProvisional ? ragText("Provisional scores excluded.") : ragText("Provisional scores included when numeric.")} {ragText("Parentheses show included / available responses. Configurations are separated; case coverage may differ between engines. These are descriptive results, not controlled rankings.")}</p>
            <details><summary>{ragText("Comparison metric configuration")}</summary><pre className="evaluation-json">{JSON.stringify(metricNames.map(({key})=>({metric:key,profile:first.metrics[key]?.metric_profile,judge:first.metrics[key]?.judge_model,embedding:first.metrics[key]?.embedding_model,strictness:first.metrics[key]?.strictness,retry:first.metrics[key]?.execution_metadata.retry_policy})),null,2)}</pre></details>
        </article>;
    })}</>;
}
