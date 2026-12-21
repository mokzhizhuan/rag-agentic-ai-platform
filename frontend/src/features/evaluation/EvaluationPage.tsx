import { ragDisplay } from '../../ragLanguage';
import { ragText } from './../../ragLanguage';

import { useMemo, useState } from 'react';

import type Keycloak from 'keycloak-js';

import { createApi } from '../../services/api';

import {
    useEvaluationActions,
} from '../../hooks/useEvaluationActions';

import {
    engineLabels,
    metricNames,
    comparisonGroups,
    metricAudit,
    isProvisional,
    isReviewRequired,
    finite,
} from './evaluationMetrics';
import {
    retrievalDescription,
    retrievalMetadata,
    abstentionProfile,
    scopeLabels,
} from './evaluationScope';
import { EvaluationOverview } from './EvaluationOverview';
import { EvaluationCharts } from './EvaluationCharts';
import { EvaluationQuality } from './EvaluationQuality';
import { EvaluationFilters } from './EvaluationFilters';
import { EvaluationPromptComparison } from './EvaluationPromptComparison';
import { emptyFilters, filterResponses, type Filters } from './evaluationFilterUtils';
import type { EvaluationDetailData } from '../../types';
import './evaluation.css';
import { AgentEvaluationPanel } from './AgentEvaluationPanel';
import { QualityStudio } from './QualityStudio';


function EvaluationDatasetDetails({
    response,
}: {
    response: EvaluationDetailData['responses'][number];
}) {

    const metadata = retrievalMetadata(response);

    return (

        <details className="evaluation-dataset-details">

            <summary>{ragText("Retrieval dataset information")}</summary>

            <dl className="evaluation-dataset-grid">

                <div>
                    <dt>{ragText("Retrieval scope")}</dt>
                    <dd>
                        {ragText(scopeLabels[
                            metadata.retrieval_scope_profile
                        ])}
                    </dd>
                </div>

                <div>
                    <dt>{ragText("Embedding provider")}</dt>
                    <dd>
                        {metadata.embedding_provider
                            ?? 'Not recorded'}
                    </dd>
                </div>

                <div>
                    <dt>{ragText("Retrieval embedding model")}</dt>
                    <dd>
                        {metadata.embedding_model
                            ?? 'Not recorded'}
                    </dd>
                </div>

                <div>
                    <dt>{ragText("Abstention profile")}</dt>
                    <dd>{abstentionProfile(response)}</dd>
                </div>

                <div>
                    <dt>{ragText("Dataset SHA-256")}</dt>
                    <dd className="evaluation-dataset-hash">
                        {metadata.dataset_sha256
                            ?? 'Not recorded'}
                    </dd>
                </div>

            </dl>

            {metadata.dataset_documents.length > 0 ? (

                <div className="evaluation-table-wrapper">

                    <table className="evaluation-table">

                        <thead>
                            <tr>
                                <th>{ragText("Document")}</th>
                                <th>{ragText("Indexed chunks")}</th>
                            </tr>
                        </thead>

                        <tbody>

                            {metadata.dataset_documents.map(
                                document => (

                                    <tr key={document.filename}>

                                        <td>
                                            {document.filename}
                                        </td>

                                        <td>
                                            {document.chunk_count}
                                        </td>

                                    </tr>

                                )
                            )}

                        </tbody>

                    </table>

                </div>

            ) : (

                <p className="evaluation-muted">
                    {ragText("Corpus identity was not recorded. Matching settings do not prove that the underlying documents were identical.")}
                </p>

            )}

        </details>
    );
}


export function EvaluationPage({
    keycloak,
}: {
    keycloak: Keycloak;
}) {

    const api = useMemo(
        () => createApi(keycloak),
        [keycloak],
    );

    const {

        overview,

        detail,

        selectedRunId,

        setSelectedRunId,

        loading,

        error,

        refresh,

    } = useEvaluationActions(api);




    return (

        <section className="evaluation-page">

            <h2>{ragText("AI Evaluation")}</h2>
            <QualityStudio api={api}/>
            <AgentEvaluationPanel api={api}/>

            <p className="evaluation-muted">
                {ragText("Local evaluation results (native RAGAS and integrated metrics). Imported experiments are read-only.")}
            </p>


            <article className="evaluation-card">

                <h3>{ragText("Evaluation experiment")}</h3>

                <div className="evaluation-controls">

                    <label>

                        <span>{ragText("Evaluation run")}</span>

                        <select
                            value={selectedRunId ?? ''}
                            disabled={
                                !overview?.runs.length
                            }
                            onChange={event => {

                                const value =
                                    event.target.value;

                                setSelectedRunId(
                                    value
                                        ? Number(value)
                                        : null
                                );
                            }}
                        >

                            {!overview?.runs.length && (
                                <option value="">
                                    {ragText("No evaluation runs")}
                                </option>
                            )}

                            {overview?.runs.map(run => (

                                <option
                                    key={run.id}
                                    value={run.id}
                                >
                                    [{run.schema_version}] {run.name}
                                </option>

                            ))}

                        </select>

                    </label>

                    <button
                        disabled={loading}
                        onClick={refresh}
                    >
                        {ragText("Refresh")} </button>

                </div>

                <p className="evaluation-muted">

                    {ragText("Available runs:")}
                    {' '}
                    {overview?.total_runs ?? '—'}

                </p>

            </article>


            {loading && (

                <p role="status">
                    {ragText("Loading evaluation results...")}
                </p>

            )}


            {error && (

                <p
                    className="evaluation-error"
                    role="alert"
                >
                    {error}
                </p>

            )}


            {!loading &&
                !error &&
                overview?.runs.length === 0 && (

                    <article className="evaluation-card">

                        <h3>{ragText("No evaluation history")}</h3>

                        <p>
                            {ragText("Import a local evaluation bundle to populate this dashboard.")}
                        </p>

                    </article>

                )}


            {detail && !loading && !error && (

                <EvaluationRunContent key={detail.run.id} detail={detail} />

            )}

        </section>

    );
}

function EvaluationRunContent({detail}:{detail:EvaluationDetailData}) {
    const [filters,setFilters]=useState<Filters>({...emptyFilters});
    const [excludeProvisional,setExcludeProvisional]=useState(false);
    const integrated = detail.run.schema_version === 'evaluation-bundle-v2';
    const responses=filterResponses(detail.responses,filters);
    const groups = comparisonGroups(responses);
    const audit = metricAudit(responses, excludeProvisional);
    const provenance = detail.run.configuration.provenance;
    const manifest = provenance && typeof provenance === 'object' && 'manifest_sha256' in provenance
        ? provenance.manifest_sha256 : null;
    const comparisonRows=filterResponses(detail.responses,{...filters,prompt:"",status:""});
    return (
                <>

                    <article className="evaluation-card">
                        <h3>{integrated ? ragText("Integrated evaluator (Bundle V2)") : 'Evaluation bundle: ' + detail.run.schema_version}</h3>
                        <p className="evaluation-muted">{ragText("Bundle versions describe evaluation methods, not generation prompt versions. Different metric protocols are not interchangeable.")}</p>
                        <p>{ragText("Numeric scores included:")} {audit.included} / {audit.numeric} {ragText("| Metric records:")} {audit.total} {ragText("| Failed:")} {audit.failed}</p>
                        {integrated ? <>
                            <p>{ragText("Provisional numeric scores:")} {audit.provisional} {ragText("| Review-required metrics:")} {audit.reviewRequired}</p>
                            <label><input type="checkbox" checked={excludeProvisional} onChange={event => setExcludeProvisional(event.target.checked)} /> {ragText("Exclude provisional scores from averages and prompt pairs")}</label>
                            <p className="evaluation-muted">{ragText("Counts reflect response filters. Exclusion affects semantic averages and prompt pairs only; all recorded scores, statuses and application quality remain visible. Unflagged does not mean manually verified.")}</p>
                            {typeof manifest === 'string' && <p className="evaluation-dataset-hash">{ragText("Reference manifest:")} {manifest}</p>}
                        </> : <p className="evaluation-muted">{ragText("Legacy runs do not record the new provisional flags.")}</p>}
                    </article>
                    <EvaluationFilters rows={detail.responses} filters={filters} onChange={setFilters} shown={responses.length} />

                    {groups.length === 0 ? (

                        <p role="status">
                            {ragText("No matching responses. Reset or change filters.")}
                        </p>

                    ) : (

                        <>

                            <p className="evaluation-muted">
                                {groups.length} {ragText("recorded comparison configuration")}{groups.length === 1 ? '' : 's'}{ragText(". Incompatible configurations are summarized separately.")}
                            </p>

                            {groups.map(([key, group], index) => (

                                <section
                                    key={key}
                                    className="evaluation-comparison-group"
                                >

                                    <article className="evaluation-card">

                                        <h3>
                                            {ragText("Evaluation configuration")} {index + 1}
                                        </h3>

                                        <p className="evaluation-muted">
                                            {retrievalDescription(group[0],ragText)}
                                        </p>

                                        <p>
                                            {group[0].prompt_profile}
                                            {' | '}
                                            {group[0].generation_model}
                                            {ragText(" | Top K ")}
                                            {group[0].top_k}
                                            {ragText(" | Threshold ")}
                                            {group[0].threshold}
                                        </p>

                                    </article>

                                    <EvaluationOverview
                                        responses={group}
                                        runId={detail.run.id}
                                    />

                                    <EvaluationCharts
                                        excludeProvisional={excludeProvisional}
                                        responses={group}
                                    />

                                    <EvaluationQuality
                                        responses={group}
                                    />

                                </section>

                            ))}

                        </>

                    )}

                    <EvaluationPromptComparison rows={comparisonRows} excludeProvisional={excludeProvisional} />

                    <article className="evaluation-card">

                        <h3>{ragText("Semantic evaluation results")}</h3>

                        <div className="evaluation-table-wrapper">

                            <table className="evaluation-table">

                                <thead>

                                    <tr>

                                        <th>{ragText("Case")}</th>

                                        <th>{ragText("Framework")}</th>

                                        <th>{ragText("Prompt")}</th>
                                        <th>{ragText("Details")}</th>

                                        {metricNames.map(metric => (

                                            <th key={metric.key}>
                                                {ragDisplay(metric.label)}
                                            </th>

                                        ))}

                                    </tr>

                                </thead>

                                <tbody>

                                    {responses.map(response => (

                                        <tr key={response.id}>

                                            <td>
                                                {response.case_id}
                                            </td>

                                            <td>
                                                {
                                                    engineLabels[
                                                        response.engine
                                                    ]
                                                }
                                            </td>

                                            <td>
                                                {
                                                    response.prompt_profile
                                                }
                                            </td>

                                            <td><details className="evaluation-response-details"><summary>{ragText("Inspect")}</summary><pre className="evaluation-json">{JSON.stringify(response,null,2)}</pre></details></td>
                                            {metricNames.map(metric => {

                                                const result =
                                                    response.metrics[
                                                        metric.key
                                                    ];

                                                const score =
                                                    result?.score;

                                                return (

                                                    <td
                                                        key={metric.key}
                                                        title={
                                                            [result?.status ?? 'Missing', result?.metric_profile, isReviewRequired(result) ? 'Review required' : null].filter(Boolean).join(' | ')
                                                        }
                                                    >

                                                        {
                                                            result?.status
                                                                === 'success'
                                                            && finite(score)
                                                                ? score.toFixed(4)
                                                                : result?.status
                                                                    ?? 'N/A'
                                                        }
                                                        {isProvisional(result) && <span className="evaluation-warning"> *{excludeProvisional ? ragText(" (excluded)") : ragText(" provisional")}</span>}
                                                        {isReviewRequired(result) && !isProvisional(result) && <span className="evaluation-warning"> {ragText("(review required)")}</span>}
                                                        {metric.key === 'factual_correctness' && result && integrated && <details>
                                                            <summary>{ragText("Precision / recall")}</summary>
                                                            <div>{ragText("Precision:")} {finite(result.execution_metadata.precision) ? result.execution_metadata.precision.toFixed(4) : 'N/A'}</div>
                                                            <div>{ragText("Recall:")} {finite(result.execution_metadata.recall) ? result.execution_metadata.recall.toFixed(4) : 'N/A'}</div>
                                                        </details>}

                                                    </td>

                                                );
                                            })}

                                        </tr>

                                    ))}

                                </tbody>

                            </table>

                        </div>

                        <p className="evaluation-muted">

                            {ragText("Undefined, failed and not-applicable results are not treated as zero.")}

                        </p>

                    </article>


                    <article className="evaluation-card">

                        <h3>{ragText("Experiment information")}</h3>

                        <p>

                            {ragText("Schema:")}
                            {' '}
                            {detail.run.schema_version}

                        </p>

                        <p>

                            {ragText("Imported:")}
                            {' '}
                            {
                                new Date(
                                    detail.run.created_at
                                ).toLocaleString()
                            }

                        </p>

                        <details>

                            <summary>
                                {ragText("Evaluation configuration")}
                            </summary>

                            <pre className="evaluation-json">

                                {
                                    JSON.stringify(
                                        detail.run.configuration,
                                        null,
                                        2,
                                    )
                                }

                            </pre>

                        </details>

                    </article>

                </>
    );
}
