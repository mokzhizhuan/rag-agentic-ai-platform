import { OptionalTranslation } from './../../OptionalTranslation';
import { ragText } from './../../ragLanguage';
import type { BenchmarkComparison, BenchmarkMetrics } from '../../types';
import { engineLabels } from './BenchmarkFrameworkSelector';

const metricRows: { key: keyof BenchmarkMetrics; label: string; unit?: string }[] = [
    { key: 'routing_ms', label: 'Routing node latency', unit: 'ms' },
    { key: 'retrieval_ms', label: 'Retrieval latency', unit: 'ms' },
    { key: 'first_token_ms', label: 'First token latency', unit: 'ms' },
    { key: 'end_to_end_first_token_ms', label: 'End-to-end first token', unit: 'ms' },
    { key: 'generation_ms', label: 'Generation duration', unit: 'ms' },
    { key: 'total_ms', label: 'Total latency', unit: 'ms' },
    { key: 'retrieved_chunks', label: 'Retrieved chunks' },
    { key: 'supplied_chunks', label: 'Supplied chunks' },
    { key: 'citation_validity_rate', label: 'Citation validity rate', unit: '%' },
    { key: 'cited_source_coverage', label: 'Cited source coverage', unit: '%' },
    { key: 'average_similarity', label: 'Average similarity' },
    { key: 'highest_similarity', label: 'Highest similarity' },
    { key: 'answer_characters', label: 'Answer characters' },
    { key: 'valid_citations', label: 'Valid inline citations' },
    { key: 'invalid_citations', label: 'Invalid inline citations' },
    { key: 'graph_nodes', label: 'Completed graph nodes' },
];

function formatMetric(value: number | null | undefined, unit?: string) {
    if (value == null || !Number.isFinite(value)) return 'N/A';
    if (unit === 'ms') return `${value.toFixed(2)} ms`;
    if (unit === '%') return `${(value * 100).toFixed(1)}%`;
    return String(value);
}

export function BenchmarkResults({ comparison }: { comparison: BenchmarkComparison }) {
    const results = comparison.results;
    if (results.length < 2) return <p>{ragText("Incomplete benchmark results.")}</p>;
    const maxLatency = Math.max(1, ...results.map(r => r.metrics.total_ms));
    const comparable = results.every(r => r.generation_performed);
    const baseline = results.find(r => r.engine === 'custom') ?? results[0];
    return <>
        <article className="benchmark-card">
            <h3>{ragText("Performance overview")}</h3>
            <div className="benchmark-summary-grid">
                {results.map(r => <div className="benchmark-stat" key={r.engine}>
                    <small>{engineLabels[r.engine]}</small>
                    <strong>{(r.metrics.total_ms / 1000).toFixed(2)} s</strong>
                    <small>{r.model}{r.engine === 'langflow' ? ragText(" (configured)") : ''} · {r.generation_performed ? ragText("Generated answer") : ragText("No generation")}</small>
                    {comparable && baseline.metrics.total_ms > 0 && <small>
                        {r.engine === baseline.engine ? ragText("Baseline") : `${((r.metrics.total_ms / baseline.metrics.total_ms - 1) * 100).toFixed(2)}% vs ${engineLabels[baseline.engine]}`}
                    </small>}
                </div>)}
            </div>
            {results.map(r => <div className="benchmark-bar-row" key={r.engine}>
                <div className="benchmark-bar-label"><strong>{engineLabels[r.engine]}</strong><span>{(r.metrics.total_ms / 1000).toFixed(2)} s</span></div>
                <div className="benchmark-bar-track"><div className={`benchmark-bar ${r.engine}`} style={{ width: `${r.metrics.total_ms / maxLatency * 100}%` }} /></div>
            </div>)}
            <p className="muted">{ragText("Execution order:")} {comparison.execution_order.map(e => engineLabels[e]).join(' → ')}</p>
            <p className="muted">{ragText("One run only. Model warm-up, caching, output length and generation settings can affect latency.")}</p>
            {results.some(r => r.engine === 'langflow') && <p className="muted">{ragText("Langflow model is the expected workflow configuration, not runtime verification. Similarity and citation metrics describe supplied evidence; retrieved and supplied counts can differ.")}</p>}
            {!comparable && <p className="muted">{ragText("At least one engine skipped generation; end-to-end generation speeds are not comparable.")}</p>}
        </article>
        <article className="benchmark-card">
            <h3>{ragText("Detailed performance metrics")}</h3>
            <div className="benchmark-table-wrapper"><table className="benchmark-table">
                <thead><tr><th>{ragText("Metric")}</th>{results.map(r => <th key={r.engine}>{engineLabels[r.engine]}</th>)}</tr></thead>
                <tbody>{metricRows.map(m => <tr key={m.key}><td>{m.label}</td>{results.map(r => <td key={r.engine}>{formatMetric(r.metrics[m.key], m.unit)}</td>)}</tr>)}</tbody>
            </table></div>
            <p className="muted">{ragText("Graph node timings exclude scheduling gaps; total latency includes them. First token means first nonempty text chunk. Langflow is non-streaming, so first-token metrics are N/A. Missing supplied counts are not treated as zero.")}</p>
        </article>
        <article className="benchmark-card">
            <h3>{ragText("Generated answer comparison")}</h3>
            <div className="benchmark-answer-grid dynamic">
                {results.map(r => <div className="benchmark-answer" key={r.engine}>
                    <h4>{engineLabels[r.engine]}</h4><small className="muted">{r.provider} · {r.model}{r.engine === 'langflow' ? ragText(" (configured) · Non-streaming") : ''}</small>
                    {r.execution_path && <p className="muted">{ragText("Execution path:")} {r.execution_path.join(' → ')}</p>}
                    <p className="benchmark-answer-text">{r.answer}</p>
                    <details className="benchmark-sources"><summary>{ragText("Sources (")}{r.sources.length})</summary>
                        {r.sources.map((s, i) => <div className="benchmark-source" key={`${s.document_id}-${s.chunk_index}-${i}`}>
                            <strong>[{i + 1}] {s.filename}</strong><OptionalTranslation text={s.filename} file /><small>{ragText("Chunk")} {s.chunk_index} {ragText("· Similarity:")} {s.similarity}</small><p>{s.excerpt}</p>
                        </div>)}
                    </details>
                </div>)}
            </div>
        </article>
    </>;
}
