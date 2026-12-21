import {ragText} from '../../ragLanguage';
import type { EvaluationResponse } from '../../types';
import { summarize, percent, ratio } from './evaluationMetrics';
export function EvaluationOverview({ responses, runId }: { responses: EvaluationResponse[]; runId: number }) {
    const s = summarize(responses);
    const cards = [
        ['Run ID', String(runId)], ['Captured responses', String(s.total)],
        ['Successful metrics', `${s.successful} / ${s.metricCount}`],
        ['Citation presence', percent(ratio(s.cited,s.required))],
        ['False refusal rate', percent(ratio(s.falseRefusals,s.answerable))],
        ['Abstention decision accuracy', percent(ratio(s.correctDecisions,s.classified))],
        ['Correct abstention rate', percent(ratio(s.correctAbstentions,s.unanswerable))],
        ['Mean pipeline latency', s.latency === null ? 'N/A' : `${(s.latency/1000).toFixed(2)} s`],
    ];
    return <div className="evaluation-stat-grid">{cards.map(([label,value]) => <article className="evaluation-stat" key={label}><small>{ragText(label)}</small><strong>{value}</strong></article>)}</div>;
}
