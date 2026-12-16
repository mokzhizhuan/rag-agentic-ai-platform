import type {
    EvaluationEngine,
    EvaluationMetricName,
    EvaluationMetricResult,
    EvaluationResponse
} from '../../types';

import {
    retrievalIdentity,
    abstentionProfile,
} from './evaluationScope';

export const engines: EvaluationEngine[] = [
    'custom',
    'langchain',
    'langgraph',
    'llamaindex',
    'langflow',
];
export const engineLabels: Record<EvaluationEngine, string> = {
    custom: 'Custom Python',
    langchain: 'LangChain',
    langgraph: 'LangGraph',
    llamaindex: 'LlamaIndex',
    langflow: 'Langflow',
};
export const metricNames: { key: EvaluationMetricName; label: string }[] = [
    { key: 'context_precision', label: 'Context precision' },
    { key: 'context_recall', label: 'Context recall' },
    { key: 'faithfulness', label: 'Faithfulness' },
    { key: 'factual_correctness', label: 'Factual correctness' },
    { key: 'answer_relevancy', label: 'Answer relevancy' },
];
export const finite = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
export const ratio = (n: number, d: number) => d > 0 ? n / d : null;
export const mean = (values: number[]) => ratio(values.reduce((a, b) => a + b, 0), values.length);
export const percent = (v: number | null) => v === null ? 'N/A' : `${(v * 100).toFixed(1)}%`;
export function summarize(rows: EvaluationResponse[]) {
    const required = rows.filter(r => r.citation_required === true);
    const cited = required.filter(r => r.citation_metrics.citation_present === true);
    const valid = cited.filter(r => r.citation_metrics.citation_indices_valid === true);
    const occurrenceRows = rows.filter(r => finite(r.citation_metrics.citation_count) && finite(r.citation_metrics.valid_citation_occurrences));
    const occurrences = occurrenceRows.reduce((n,r) => n+r.citation_metrics.citation_count,0);
    const validOccurrences = occurrenceRows.reduce((n,r) => n+r.citation_metrics.valid_citation_occurrences,0);
    const answerable = rows.filter(r => r.abstention_metrics.answerable === true && typeof r.abstention_metrics.false_refusal === 'boolean');
    const unanswerable = rows.filter(r => r.abstention_metrics.answerable === false && typeof r.abstention_metrics.correct_abstention === 'boolean');
    const classified = rows.filter(r => typeof r.abstention_metrics.abstention_decision_correct === 'boolean');
    const falseRefusals = answerable.filter(r => r.abstention_metrics.false_refusal === true).length;
    const correctAbstentions = unanswerable.filter(r => r.abstention_metrics.correct_abstention === true).length;
    const correctDecisions = classified.filter(r => r.abstention_metrics.abstention_decision_correct === true).length;
    const latencies = rows.map(r => r.performance_metrics.total_ms).filter(finite).filter(n => n >= 0);
    const metrics = rows.flatMap(r => Object.values(r.metrics));
    return { required: required.length, cited: cited.length, valid: valid.length, occurrences, validOccurrences,
        answerable: answerable.length, unanswerable: unanswerable.length, classified: classified.length,
        falseRefusals, correctAbstentions, correctDecisions, total: rows.length,
        missingCitations: required.filter(r => r.citation_metrics.citation_present === false).length,
        manualReview: rows.filter(r => r.abstention_metrics.manual_review_required === true).length,
        latency: mean(latencies), latencyCount: latencies.length,
        successful: metrics.filter(m => m.status === 'success' && finite(m.score)).length, metricCount: metrics.length };
}
export function isProvisional(metric: EvaluationMetricResult | undefined): boolean {
    return metric?.execution_metadata?.score_provisional === true;
}
export function isReviewRequired(metric: EvaluationMetricResult | undefined): boolean {
    return metric?.execution_metadata?.review_required === true;
}
export function eligibleScore(metric: EvaluationMetricResult | undefined, excludeProvisional = false): metric is EvaluationMetricResult & {score: number} {
    return metric?.status === 'success' && finite(metric.score)
        && (!excludeProvisional || !isProvisional(metric));
}
export function metricAudit(rows: EvaluationResponse[], excludeProvisional = false) {
    const metrics = rows.flatMap(row => Object.values(row.metrics));
    return {
        total: metrics.length,
        numeric: metrics.filter(m => eligibleScore(m)).length,
        included: metrics.filter(m => eligibleScore(m, excludeProvisional)).length,
        provisional: metrics.filter(m => eligibleScore(m) && isProvisional(m)).length,
        reviewRequired: metrics.filter(isReviewRequired).length,
        failed: metrics.filter(m => m?.status === 'failed').length,
    };
}
export function metricAverage(rows: EvaluationResponse[], key: EvaluationMetricName, excludeProvisional = false) {
    const scores = rows.map(r => r.metrics[key]).filter(m => eligibleScore(m, excludeProvisional)).map(m => m!.score as number);
    return { value: mean(scores), count: scores.length, total: rows.length };
}
// Never pool distinct prompt/model/retrieval configurations into one comparison.

// Shared comparison configuration for framework and prompt evaluation.
export function comparisonConfiguration(
    row: EvaluationResponse,
    includePrompt = true,
) {

    return [
        includePrompt
            ? row.prompt_profile
            : null,

        row.provider,
        row.generation_model,
        row.top_k,
        row.threshold,
        row.quality_profile,

        retrievalIdentity(row),

        abstentionProfile(row),

        metricNames.map(({ key }) => {

            const metric = row.metrics[key];

            return metric
                ? [
                    metric.metric_profile,
                    metric.judge_model,
                    metric.embedding_model,
                    metric.strictness,
                    metric.execution_metadata.retry_policy,
                ]
                : null;
        }),
    ];
}

export function comparisonKey(
    row: EvaluationResponse,
    includePrompt = true,
): string {

    return JSON.stringify(
        comparisonConfiguration(row, includePrompt)
    );
}

// Never pool distinct recorded configurations.
export function comparisonGroups(
    rows: EvaluationResponse[],
) {

    const groups = new Map<
        string,
        EvaluationResponse[]
    >();

    for (const row of rows) {

        const key = comparisonKey(row);

        const group = groups.get(key) ?? [];

        group.push(row);

        groups.set(key, group);
    }

    return Array.from(groups.entries());
}
