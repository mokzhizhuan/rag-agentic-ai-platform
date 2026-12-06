
import type {
    EvaluationResponse,
    EvaluationMetricStatus,
} from '../../types';

import {
    metricNames,
    eligibleScore,
    comparisonKey,
} from './evaluationMetrics';

import {
    retrievalMetadata,
    abstentionProfile,
    datasetFilterKey,
} from './evaluationScope';

export type Filters = {
    engine: string;
    prompt: string;
    caseId: string;
    status: string;
    scope: string;
    dataset: string;
    abstention: string;
};

export const emptyFilters: Filters = {
    engine: '',
    prompt: '',
    caseId: '',
    status: '',
    scope: '',
    dataset: '',
    abstention: '',
};

export const statuses: EvaluationMetricStatus[] = [
    'success',
    'failed',
    'undefined',
    'not_applicable',
];

export function filterResponses(
    rows: EvaluationResponse[],
    f: Filters,
) {

    return rows.filter(row => {

        const metadata = retrievalMetadata(row);

        return (
            (!f.engine || row.engine === f.engine)

            && (!f.prompt
                || row.prompt_profile === f.prompt)

            && (!f.caseId
                || row.case_id === f.caseId)

            && (!f.status
                || Object.values(row.metrics).some(
                    metric => metric.status === f.status
                ))

            && (!f.scope
                || metadata.retrieval_scope_profile
                    === f.scope)

            && (!f.dataset
                || datasetFilterKey(row) === f.dataset)

            && (!f.abstention
                || abstentionProfile(row) === f.abstention)
        );
    });
}

// Pair only one observation per prompt profile,
// with otherwise matching recorded configuration.
export function promptPairs(
    rows: EvaluationResponse[],
) {

    const groups = new Map<
        string,
        EvaluationResponse[]
    >();

    for (const row of rows) {

        if (![
            'original-v1',
            'grounded-v2',
        ].includes(row.prompt_profile)) {

            continue;
        }

        const key = JSON.stringify([
            row.case_id,
            row.engine,
            row.abstention_metrics.answerable,
            comparisonKey(row, false),
        ]);

        const group = groups.get(key) ?? [];

        group.push(row);

        groups.set(key, group);
    }

    const pairs: {
        before: EvaluationResponse;
        after: EvaluationResponse;
    }[] = [];

    let unmatched = 0;
    let ambiguous = 0;

    for (const group of groups.values()) {

        const before = group.filter(
            row => row.prompt_profile === 'original-v1'
        );

        const after = group.filter(
            row => row.prompt_profile === 'grounded-v2'
        );

        if (before.length > 1 || after.length > 1) {

            ambiguous += group.length;

        } else if (
            before.length === 1
            && after.length === 1
        ) {

            pairs.push({
                before: before[0],
                after: after[0],
            });

        } else {

            unmatched += group.length;
        }
    }

    return {
        pairs,
        unmatched,
        ambiguous,
    };
}

export function pairedScore(
    a: EvaluationResponse,
    b: EvaluationResponse,
    key: typeof metricNames[number]['key'],
    excludeProvisional = false,
) {

    const x = a.metrics[key];
    const y = b.metrics[key];

    return (
        eligibleScore(x, excludeProvisional)
        && eligibleScore(y, excludeProvisional)
    )
        ? {
            before: x.score,
            after: y.score,
            delta: y.score - x.score,
        }
        : null;
}
