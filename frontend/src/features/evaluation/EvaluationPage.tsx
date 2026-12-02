
import { useMemo, useState } from 'react';

import type Keycloak from 'keycloak-js';

import { createApi } from '../../services/api';

import {
    useEvaluationActions,
} from '../../hooks/useEvaluationActions';

import { engineLabels, metricNames } from './evaluationMetrics';
import { EvaluationOverview } from './EvaluationOverview';
import { EvaluationCharts } from './EvaluationCharts';
import { EvaluationQuality } from './EvaluationQuality';
import { EvaluationFilters } from './EvaluationFilters';
import { EvaluationPromptComparison } from './EvaluationPromptComparison';
import { emptyFilters, filterResponses, type Filters } from './evaluationFilterUtils';
import type { EvaluationDetailData } from '../../types';
import './evaluation.css';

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
    const comparisonRows=filterResponses(detail.responses,{...filters,prompt:"",status:""});
    return (
                <>

                    <EvaluationFilters rows={detail.responses} filters={filters} onChange={setFilters} shown={responses.length} />
                    <EvaluationOverview responses={responses} runId={detail.run.id} />
                    {responses.length > 0 ? <EvaluationCharts responses={responses} /> : <p role="status">No matching responses. Reset or change filters.</p>}
                    <EvaluationQuality responses={responses} />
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
