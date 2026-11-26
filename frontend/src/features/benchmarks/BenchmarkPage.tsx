
import type Keycloak from 'keycloak-js';

import { useMemo } from 'react';

import { createApi } from '../../services/api';
import { useBenchmarkActions } from '../../hooks/useBenchmarkActions';

import { BenchmarkResults } from './BenchmarkResults';

import '../../phase10-benchmarks.css';


export function BenchmarkPage({
    keycloak
}: {
    keycloak: Keycloak;
}) {

    const api = useMemo(
        () => createApi(keycloak),
        [keycloak]
    );

    const {
        question,
        setQuestion,
        reverseOrder,
        setReverseOrder,
        running,
        error,
        comparison,
        runComparison,
    } = useBenchmarkActions(api);


    return (
        <section className="benchmark-studio">

            <h2>AI Framework Benchmarks</h2>

            <article className="benchmark-card">

                <h3>Benchmark configuration</h3>

                <p className="muted">
                    Compare Custom Python and LangChain using
                    the same question and authorized document collection.
                </p>

                <div className="benchmark-config-grid">

                    <div>
                        <small>Provider</small>
                        <strong>Ollama · Local</strong>
                    </div>

                    <div>
                        <small>Mode</small>
                        <strong>Standard RAG</strong>
                    </div>

                    <div>
                        <small>Frameworks</small>
                        <strong>Custom Python / LangChain</strong>
                    </div>

                    <div>
                        <small>Execution</small>
                        <strong>Sequential</strong>
                    </div>

                </div>

                <label className="benchmark-label">
                    Benchmark question
                </label>

                <textarea
                    className="benchmark-question"
                    value={question}
                    maxLength={1000}
                    rows={4}
                    disabled={running}
                    onChange={e => setQuestion(e.target.value)}
                    placeholder="Ask a question about your indexed documents..."
                />

                <label className="benchmark-checkbox">

                    <input
                        type="checkbox"
                        checked={reverseOrder}
                        disabled={running}
                        onChange={e => setReverseOrder(e.target.checked)}
                    />

                    Run LangChain first

                </label>

                <p className="muted">
                    Execution order: {
                        reverseOrder
                            ? 'LangChain → Custom Python'
                            : 'Custom Python → LangChain'
                    }
                </p>

                <button
                    className="benchmark-run-button"
                    disabled={running || question.trim().length < 2}
                    onClick={() => void runComparison()}
                >
                    {running ? 'Running benchmarks...' : 'Run comparison'}
                </button>


                {running && (
                    <div className="benchmark-loading" role="status">

                        <span className="benchmark-spinner" />

                        Comparing both frameworks using Ollama.
                        Results appear after both executions finish.

                    </div>
                )}


                {error && (
                    <p className="error" role="alert">
                        {error}
                    </p>
                )}

            </article>


            {comparison && (
                <BenchmarkResults comparison={comparison} />
            )}


            {!comparison && !running && !error && (
                <article className="benchmark-card">
                    <h3>Benchmark results</h3>

                    <p className="muted">
                        Run a comparison to view measured performance,
                        retrieved sources and generated answers.
                    </p>
                </article>
            )}

        </section>
    );
}
