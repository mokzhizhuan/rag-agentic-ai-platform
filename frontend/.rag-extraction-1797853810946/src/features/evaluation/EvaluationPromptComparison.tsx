import { ragText } from './../../ragLanguage';

import type {
    EvaluationResponse,
} from '../../types';

import {
    engines,
    engineLabels,
    metricNames,
    mean,
    comparisonGroups,
} from './evaluationMetrics';

import {
    promptPairs,
    pairedScore,
} from './evaluationFilterUtils';

export function EvaluationPromptComparison({
    rows,
    excludeProvisional = false,
}: {
    rows: EvaluationResponse[];
    excludeProvisional?: boolean;
}) {

    const {
        pairs,
        unmatched,
        ambiguous,
    } = promptPairs(rows);

    const fmt = (value: number | null) =>
        value === null
            ? 'N/A'
            : value.toFixed(4);

    return (

        <article className="evaluation-card">

            <h3>Original V1 vs Grounded V2</h3>

            <p className="evaluation-muted">
                Within this run, prompt pairs are matched
                by case, framework, model, dataset identity,
                retrieval settings, quality profile,
                abstention version and evaluator settings.
                Framework, case, retrieval scope, dataset
                and abstention filters apply.
                Prompt and metric-status filters are ignored
                here to retain both sides.
            </p>

            <p>
                {ragText("Matched pairs:")} {pairs.length}
                {' · '}
                {ragText("Unmatched responses:")} {unmatched}
                {' · '}
                Ambiguous responses excluded: {ambiguous}
            </p>

            {pairs.length === 0 ? (

                <p>
                    No comparable prompt pairs yet.
                    Import a run containing both prompt profiles.
                </p>

            ) : (

                <div className="evaluation-table-wrapper">

                    <table className="evaluation-table">

                        <thead>

                            <tr>
                                <th>{ragText("Recorded configuration")}</th>
                                <th>{ragText("Framework")}</th>
                                <th>{ragText("Metric")}</th>
                                <th>Original V1</th>
                                <th>Grounded V2</th>
                                <th>{ragText("Mean delta (V2 − V1)")}</th>
                                <th>Included / pairs</th>
                            </tr>

                        </thead>

                        <tbody>

                            {comparisonGroups(
                                pairs.map(pair => pair.before)
                            ).flatMap(
                                ([config, members], index) =>

                                    engines.map(engine => {

                                        const ids = new Set(
                                            members.map(
                                                row => row.id
                                            )
                                        );

                                        const group = pairs.filter(
                                            pair =>
                                                pair.before.engine
                                                    === engine
                                                && ids.has(
                                                    pair.before.id
                                                )
                                        );

                                        if (group.length === 0) {
                                            return null;
                                        }

                                        return metricNames.map(
                                            ({ key, label }) => {

                                                const valid = group
                                                    .map(pair =>
                                                        pairedScore(
                                                            pair.before,
                                                            pair.after,
                                                            key,
                                                            excludeProvisional,
                                                        )
                                                    )
                                                    .filter(
                                                        value =>
                                                            value !== null
                                                    );

                                                return (

                                                    <tr
                                                        key={
                                                            `${config}-${engine}-${key}`
                                                        }
                                                    >

                                                        <td title={config}>

                                                            {ragText("Group")} {index + 1}:
                                                            {' '}
                                                            {
                                                                group[0]
                                                                    .before
                                                                    .generation_model
                                                            }

                                                            {' · K '}

                                                            {
                                                                group[0]
                                                                    .before
                                                                    .top_k
                                                            }

                                                            {' · '}

                                                            {
                                                                group[0]
                                                                    .before
                                                                    .threshold
                                                            }

                                                        </td>

                                                        <td>
                                                            {
                                                                engineLabels[
                                                                    engine
                                                                ]
                                                            }
                                                        </td>

                                                        <td>{label}</td>

                                                        <td>
                                                            {
                                                                fmt(
                                                                    mean(
                                                                        valid.map(
                                                                            value =>
                                                                                value.before
                                                                        )
                                                                    )
                                                                )
                                                            }
                                                        </td>

                                                        <td>
                                                            {
                                                                fmt(
                                                                    mean(
                                                                        valid.map(
                                                                            value =>
                                                                                value.after
                                                                        )
                                                                    )
                                                                )
                                                            }
                                                        </td>

                                                        <td>
                                                            {
                                                                fmt(
                                                                    mean(
                                                                        valid.map(
                                                                            value =>
                                                                                value.delta
                                                                        )
                                                                    )
                                                                )
                                                            }
                                                        </td>

                                                        <td>
                                                            {valid.length}
                                                            {' / '}
                                                            {group.length}
                                                        </td>

                                                    </tr>

                                                );
                                            }
                                        );
                                    })
                            )}

                        </tbody>

                    </table>

                </div>

            )}

            <p className="evaluation-muted">
                Only pairs with successful finite scores
                contribute to each metric. {excludeProvisional ? "Pairs containing a provisional score are excluded for that metric." : "Provisional numeric scores are included."}
                Differences are descriptive, not causal.
                Historical and owner-wide evaluations
                do not establish identical corpus contents.
                Controlled dataset fingerprints identify
                the recorded corpus but do not prove
                identical retrieved passages.
                Other prompt profiles are excluded.
            </p>

        </article>
    );
}
