import { ragText } from './../../ragLanguage';
import type { EvaluationResponse } from '../../types';
import { summarize, percent, ratio } from './evaluationMetrics';
export function EvaluationQuality({ responses }: { responses: EvaluationResponse[] }) {
    const s = summarize(responses);
    const rows = [
        ['Citation presence',s.cited,s.required], ['Valid cited answers',s.valid,s.required],
        ['Citation index validity (occurrences)',s.validOccurrences,s.occurrences],
        ['False refusal rate',s.falseRefusals,s.answerable], ['Correct abstention rate',s.correctAbstentions,s.unanswerable],
        ['Abstention decision accuracy',s.correctDecisions,s.classified], ['Classification coverage',s.classified,s.total],
    ] as const;
    return <article className="evaluation-card"><h3>{ragText("Application quality")}</h3>
        <div className="evaluation-table-wrapper"><table className="evaluation-table"><thead><tr><th>{ragText("Metric")}</th><th>{ragText("Count / eligible")}</th><th>{ragText("Rate")}</th></tr></thead><tbody>{rows.map(([name,n,d]) => <tr key={name}><td>{ragText(name)}</td><td>{n} / {d}</td><td>{percent(ratio(n,d))}</td></tr>)}</tbody></table></div>
        {s.missingCitations > 0 && <p className="evaluation-warning">{s.missingCitations} {ragText("of")} {s.required} {ragText("citation-required responses lack inline citations.")}</p>}
        <p>{ragText("Manual review required:")} {s.manualReview} / {s.total}</p>
        <p className="evaluation-muted">{ragText("N/A means no eligible observations. Citation index validity is not evidence of claim support. Abstention classification measures the decision to answer or refuse, not factual correctness.")}</p>
    </article>;
}
