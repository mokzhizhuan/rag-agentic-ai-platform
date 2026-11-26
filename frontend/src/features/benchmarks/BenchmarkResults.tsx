
import type {
    BenchmarkComparison,
    BenchmarkMetrics,
} from '../../types';


type Props = {
    comparison: BenchmarkComparison;
};


const metricRows: {
    key: keyof BenchmarkMetrics;
    label: string;
    unit?: string;
}[] = [
    { key: 'retrieval_ms', label: 'Retrieval latency', unit: 'ms' },
    { key: 'first_token_ms', label: 'First token latency', unit: 'ms' },
    { key: 'end_to_end_first_token_ms', label: 'End-to-end first token', unit: 'ms' },
    { key: 'generation_ms', label: 'Generation duration', unit: 'ms' },
    { key: 'total_ms', label: 'Total latency', unit: 'ms' },
    { key: 'retrieved_chunks', label: 'Retrieved chunks' },
    { key: 'average_similarity', label: 'Average similarity' },
    { key: 'highest_similarity', label: 'Highest similarity' },
    { key: 'answer_characters', label: 'Answer characters' },
    { key: 'valid_citations', label: 'Valid inline citations' },
    { key: 'invalid_citations', label: 'Invalid inline citations' },
];


function formatMetric(
    value: number | null | undefined,
    unit?: string,
) {
    if (value === null || value === undefined) {
        return 'N/A';
    }

    if (unit === 'ms') {
        return `${value.toFixed(2)} ms`;
    }

    return String(value);
}


export function BenchmarkResults({ comparison }: Props) {

    const custom = comparison.results.find(
        result => result.engine === 'custom'
    );

    const langchain = comparison.results.find(
        result => result.engine === 'langchain'
    );

    if (!custom || !langchain) {
        return <p>Incomplete benchmark results.</p>;
    }

    const customTotal = custom.metrics.total_ms;
    const langchainTotal = langchain.metrics.total_ms;

    const maxLatency = Math.max(
        customTotal,
        langchainTotal,
        1,
    );

    const change = customTotal > 0
        ? ((langchainTotal - customTotal) / customTotal) * 100
        : null;

    const comparable =
        custom.generation_performed &&
        langchain.generation_performed;


    return (
        <>

            {/* Performance summary */}
            <article className="benchmark-card">

                <h3>Performance overview</h3>

                <div className="benchmark-summary-grid">

                    <div className="benchmark-stat">
                        <small>Custom Python</small>

                        <strong>
                            {(customTotal / 1000).toFixed(2)} s
                        </strong>

                        <small>{custom.model}</small>
                    </div>

                    <div className="benchmark-stat">
                        <small>LangChain</small>

                        <strong>
                            {(langchainTotal / 1000).toFixed(2)} s
                        </strong>

                        <small>{langchain.model}</small>
                    </div>

                    <div className="benchmark-stat">
                        <small>LangChain latency change</small>

                        <strong>
                            {comparable && change !== null
                                ? `${change > 0 ? '+' : ''}${change.toFixed(2)}%`
                                : 'N/A'}
                        </strong>

                        <small>This run only</small>
                    </div>

                </div>


                {/* Latency bars */}
                {comparison.results.map(result => (

                    <div
                        className="benchmark-bar-row"
                        key={result.engine}
                    >

                        <div className="benchmark-bar-label">

                            <strong>
                                {result.engine === 'custom'
                                    ? 'Custom Python'
                                    : 'LangChain'}
                            </strong>

                            <span>
                                {(result.metrics.total_ms / 1000).toFixed(2)} s
                            </span>

                        </div>

                        <div className="benchmark-bar-track">

                            <div
                                className={`benchmark-bar ${result.engine}`}
                                style={{
                                    width: `${result.metrics.total_ms / maxLatency * 100}%`
                                }}
                            />

                        </div>

                    </div>

                ))}


                <p className="muted">
                    Execution order: {
                        comparison.execution_order
                            .map(engine =>
                                engine === 'custom'
                                    ? 'Custom Python'
                                    : 'LangChain'
                            )
                            .join(' → ')
                    }
                </p>

                <p className="muted">
                    Results may be affected by model warm-up,
                    caching and generation settings.
                </p>

                {!comparable && (
                    <p className="muted">
                        At least one engine did not perform generation.
                        End-to-end generation speed cannot be compared.
                    </p>
                )}

            </article>


            {/* Detailed metrics */}
            <article className="benchmark-card">

                <h3>Detailed performance metrics</h3>

                <div className="benchmark-table-wrapper">

                    <table className="benchmark-table">

                        <thead>
                            <tr>
                                <th>Metric</th>
                                <th>Custom Python</th>
                                <th>LangChain</th>
                            </tr>
                        </thead>

                        <tbody>

                            {metricRows.map(metric => (

                                <tr key={metric.key}>

                                    <td>{metric.label}</td>

                                    <td>
                                        {formatMetric(
                                            custom.metrics[metric.key],
                                            metric.unit
                                        )}
                                    </td>

                                    <td>
                                        {formatMetric(
                                            langchain.metrics[metric.key],
                                            metric.unit
                                        )}
                                    </td>

                                </tr>

                            ))}

                        </tbody>

                    </table>

                </div>

            </article>


            {/* Answer comparison */}
            <article className="benchmark-card">

                <h3>Generated answer comparison</h3>

                <div className="benchmark-answer-grid">

                    {[custom, langchain].map(result => (

                        <div
                            className="benchmark-answer"
                            key={result.engine}
                        >

                            <h4>
                                {result.engine === 'custom'
                                    ? 'Custom Python'
                                    : 'LangChain'}
                            </h4>

                            <small className="muted">
                                {result.provider} · {result.model}
                            </small>

                            <p className="benchmark-answer-text">
                                {result.answer}
                            </p>

                            <details className="benchmark-sources">

                                <summary>
                                    Sources ({result.sources.length})
                                </summary>

                                {result.sources.map((source, index) => (

                                    <div
                                        className="benchmark-source"
                                        key={`${source.document_id}-${source.chunk_index}`}
                                    >

                                        <strong>
                                            [{index + 1}] {source.filename}
                                        </strong>

                                        <small>
                                            Chunk {source.chunk_index}
                                            {' · '}
                                            Similarity: {source.similarity}
                                        </small>

                                        <p>{source.excerpt}</p>

                                    </div>

                                ))}

                            </details>

                        </div>

                    ))}

                </div>

            </article>

        </>
    );
}
