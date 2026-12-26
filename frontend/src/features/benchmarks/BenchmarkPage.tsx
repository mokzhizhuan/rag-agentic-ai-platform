import { ragText } from './../../ragLanguage';

import type Keycloak from 'keycloak-js';

import { useMemo } from 'react';

import { createApi } from '../../services/api';
import { useBenchmarkActions } from '../../hooks/useBenchmarkActions';

import { BenchmarkResults } from './BenchmarkResults';
import { ReliabilityReport } from './ReliabilityReport';
import { BenchmarkFrameworkSelector } from './BenchmarkFrameworkSelector';

import '../../benchmarks.css';


export function BenchmarkPage({
    keycloak,
    mayCompare
}: {
    keycloak: Keycloak;
    mayCompare: boolean;
}) {

    const api = useMemo(
        () => createApi(keycloak),
        [keycloak]
    );

    const {
        question,
        setQuestion,
        engines,
        setEngines,
        order,
        setOrder,
        running,
        error,
        comparison,
        runComparison,
    } = useBenchmarkActions(api);


    return (
        <section className="benchmark-studio">

            <h2>{ragText("AI Framework Benchmarks")}</h2>

            {mayCompare && <>
            <article className="benchmark-card">

                <h3>{ragText("Benchmark configuration")}</h3>

                <p className="muted">
                    {ragText("Compare selected AI frameworks using the same question and authorized document collection.")}
                </p>

                <div className="benchmark-config-grid">

                    <div>
                        <small>{ragText("Provider")}</small>
                        <strong>{ragText("Ollama · Local")}</strong>
                    </div>

                    <div>
                        <small>{ragText("Mode")}</small>
                        <strong>{ragText("Standard RAG")}</strong>
                    </div>

                    <div>
                        <small>{ragText("Frameworks")}</small>
                        <strong>{engines.length}{ragText("/5 selected")}</strong>
                    </div>

                    <div>
                        <small>{ragText("Execution")}</small>
                        <strong>{ragText("Sequential")}</strong>
                    </div>

                </div>

                <label className="benchmark-label">
                    {ragText("Benchmark question")}
                </label>

                <textarea
                    className="benchmark-question"
                    value={question}
                    maxLength={1000}
                    rows={4}
                    disabled={running}
                    onChange={e => setQuestion(e.target.value)}
                    placeholder={ragText("Ask a question about your indexed documents...")}
                />

                <BenchmarkFrameworkSelector engines={engines} setEngines={setEngines}
                    order={order} setOrder={setOrder} running={running} />

                <button className="benchmark-run-button primary"
                    disabled={running || engines.length < 2 || Array.from(question.trim()).length < 2 || Array.from(question.trim()).length > 1000}
                    onClick={() => void runComparison()}
                >
                    {running ? ragText("Running benchmarks...") : ragText("Run comparison")}
                </button>


                {running && (
                    <div className="benchmark-loading" role="status">

                        <span className="benchmark-spinner" />

                        {ragText("Comparing selected frameworks using Ollama. Results appear after all executions finish.")}
                        {engines.includes('langflow') && ' Langflow returns a complete answer without streaming.'}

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
                    <h3>{ragText("Benchmark results")}</h3>

                    <p className="muted">
                        {ragText("Run a comparison to view measured performance, retrieved sources and generated answers.")}
                    </p>
                </article>
            )}
            </>}

            <ReliabilityReport api={api} />

        </section>
    );
}
