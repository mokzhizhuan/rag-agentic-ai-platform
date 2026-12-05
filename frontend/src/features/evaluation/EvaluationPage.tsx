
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


function EvaluationDatasetDetails({
    response,
}: {
    response: EvaluationDetailData['responses'][number];
}) {

    const metadata = retrievalMetadata(response);

    return (

        <details className="evaluation-dataset-details">

            <summary>Retrieval dataset information</summary>

            <dl className="evaluation-dataset-grid">

                <div>
                    <dt>Retrieval scope</dt>
                    <dd>
                        {scopeLabels[
                            metadata.retrieval_scope_profile
                        ]}
                    </dd>
                </div>

                <div>
                    <dt>Embedding provider</dt>
                    <dd>
                        {metadata.embedding_provider
                            ?? 'Not recorded'}
                    </dd>
                </div>

                <div>
                    <dt>Retrieval embedding model</dt>
                    <dd>
                        {metadata.embedding_model
                            ?? 'Not recorded'}
                    </dd>
                </div>

                <div>
                    <dt>Abstention profile</dt>
                    <dd>{abstentionProfile(response)}</dd>
                </div>

                <div>
                    <dt>Dataset SHA-256</dt>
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
                                <th>Document</th>
                                <th>Indexed chunks</th>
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
                    Corpus identity was not recorded.
                    Matching settings do not prove that
                    the underlying documents were identical.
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

            <h2>AI Evaluation</h2>

            <p className="evaluation-muted">
                Local RAGAS evaluation results.
                Imported experiments are read-only.
            </p>


            <article className="evaluation-card">

                <h3>Evaluation experiment</h3>

                <div className="evaluation-controls">

                    <label>

                        <span>Evaluation run</span>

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
                                    No evaluation runs
                                </option>
                            )}

                            {overview?.runs.map(run => (

                                <option
                                    key={run.id}
                                    value={run.id}
                                >
                                    {run.name}
                                </option>

                            ))}

                        </select>

                    </label>

                    <button
                        disabled={loading}
                        onClick={refresh}
                    >
                        Refresh
                    </button>

                </div>

                <p className="evaluation-muted">

                    Available runs:
                    {' '}
                    {overview?.total_runs ?? '—'}

                </p>

            </article>


            {loading && (

                <p role="status">
                    Loading evaluation results...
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

                        <h3>No evaluation history</h3>

                        <p>
                            Import a local evaluation bundle
                            to populate this dashboard.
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
    const responses=filterResponses(detail.responses,filters);
    const groups = comparisonGroups(responses);
    const comparisonRows=filterResponses(detail.responses,{...filters,prompt:"",status:""});
    return (
                <>

                    <EvaluationFilters rows={detail.responses} filters={filters} onChange={setFilters} shown={responses.length} />

                    {groups.length === 0 ? (

                        <p role="status">
                            No matching responses.
                            Reset or change filters.
                        </p>

                    ) : (

                        <>

                            <p className="evaluation-muted">
                                {groups.length} recorded comparison
                                configuration{groups.length === 1 ? '' : 's'}.
                                Incompatible configurations are summarized
                                separately.
                            </p>

                            {groups.map(([key, group], index) => (

                                <section
                                    key={key}
                                    className="evaluation-comparison-group"
                                >

                                    <article className="evaluation-card">

                                        <h3>
                                            Evaluation configuration {index + 1}
                                        </h3>

                                        <p className="evaluation-muted">
                                            {retrievalDescription(group[0])}
                                        </p>

                                        <p>
                                            {group[0].prompt_profile}
                                            {' | '}
                                            {group[0].generation_model}
                                            {' | Top K '}
                                            {group[0].top_k}
                                            {' | Threshold '}
                                            {group[0].threshold}
                                        </p>

                                    </article>

                                    <EvaluationOverview
                                        responses={group}
                                        runId={detail.run.id}
                                    />

                                    <EvaluationCharts
                                        responses={group}
                                    />

                                    <EvaluationQuality
                                        responses={group}
                                    />

                                </section>

                            ))}

                        </>

                    )}

                    <EvaluationPromptComparison rows={comparisonRows} />

                    <article className="evaluation-card">

                        <h3>Semantic evaluation results</h3>

                        <div className="evaluation-table-wrapper">

                            <table className="evaluation-table">

                                <thead>

                                    <tr>

                                        <th>Case</th>

                                        <th>Framework</th>

                                        <th>Prompt</th>
                                        <th>Details</th>

                                        {metricNames.map(metric => (

                                            <th key={metric.key}>
                                                {metric.label}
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

                                            <td><details className="evaluation-response-details"><summary>Inspect</summary><pre className="evaluation-json">{JSON.stringify(response,null,2)}</pre></details></td>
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
                                                            result?.status
                                                            ?? 'Missing'
                                                        }
                                                    >

                                                        {
                                                            result?.status
                                                                === 'success'
                                                            && score != null
                                                                ? score.toFixed(4)
                                                                : result?.status
                                                                    ?? 'N/A'
                                                        }

                                                    </td>

                                                );
                                            })}

                                        </tr>

                                    ))}

                                </tbody>

                            </table>

                        </div>

                        <p className="evaluation-muted">

                            Undefined, failed and not-applicable
                            results are not treated as zero.

                        </p>

                    </article>


                    <article className="evaluation-card">

                        <h3>Experiment information</h3>

                        <p>

                            Schema:
                            {' '}
                            {detail.run.schema_version}

                        </p>

                        <p>

                            Imported:
                            {' '}
                            {
                                new Date(
                                    detail.run.created_at
                                ).toLocaleString()
                            }

                        </p>

                        <details>

                            <summary>
                                Evaluation configuration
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
