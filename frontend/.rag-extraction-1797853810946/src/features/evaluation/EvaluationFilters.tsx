import { ragText } from './../../ragLanguage';

import type {
    EvaluationResponse,
} from '../../types';

import { engineLabels } from './evaluationMetrics';

import {
    emptyFilters,
    statuses,
    type Filters,
} from './evaluationFilterUtils';

import {
    retrievalMetadata,
    abstentionProfile,
    datasetFilterKey,
    datasetLabel,
    scopeLabels,
} from './evaluationScope';

type FilterOption = {
    value: string;
    label: string;
};

function unique(values: string[]) {

    return [...new Set(values)].sort();
}

function simpleOptions(
    values: string[],
): FilterOption[] {

    return unique(values).map(value => ({
        value,
        label: value,
    }));
}

export function EvaluationFilters({
    rows,
    filters,
    onChange,
    shown,
}: {
    rows: EvaluationResponse[];
    filters: Filters;
    onChange: (filters: Filters) => void;
    shown: number;
}) {

    const datasets = new Map<string, string>();

    for (const row of rows) {

        datasets.set(
            datasetFilterKey(row),
            datasetLabel(row),
        );
    }

    const fields: {
        key: keyof Filters;
        label: string;
        options: FilterOption[];
    }[] = [
        {
            key: 'engine',
            label: 'Framework',
            options: [...new Set(
                rows.map(row => row.engine)
            )].map(engine => ({
                value: engine,
                label: engineLabels[engine],
            })),
        },
        {
            key: 'prompt',
            label: 'Prompt profile',
            options: simpleOptions(
                rows.map(row => row.prompt_profile)
            ),
        },
        {
            key: 'caseId',
            label: 'Benchmark case',
            options: simpleOptions(
                rows.map(row => row.case_id)
            ),
        },
        {
            key: 'status',
            label: 'Metric status',
            options: simpleOptions(statuses),
        },
        {
            key: 'scope',
            label: 'Retrieval scope',
            options: [...new Set(
                rows.map(row =>
                    retrievalMetadata(row)
                        .retrieval_scope_profile
                )
            )].map(profile => ({
                value: profile,
                label: scopeLabels[profile],
            })),
        },
        {
            key: 'dataset',
            label: 'Dataset configuration',
            options: [...datasets.entries()]
                .map(([value, label]) => ({
                    value,
                    label,
                })),
        },
        {
            key: 'abstention',
            label: 'Abstention profile',
            options: simpleOptions(
                rows.map(abstentionProfile)
            ),
        },
    ];

    return (
        <article className="evaluation-card">

            <h3>{ragText("Evaluation filters")}</h3>

            <div className="evaluation-filter-grid">

                {fields.map(({ key, label, options }) => (

                    <label key={key}>

                        <span>{label}</span>

                        <select
                            value={filters[key]}
                            onChange={event =>
                                onChange({
                                    ...filters,
                                    [key]: event.target.value,
                                })
                            }
                        >

                            <option value="">{ragText("All")}</option>

                            {options.map(option => (

                                <option
                                    key={option.value}
                                    value={option.value}
                                >
                                    {option.label}
                                </option>

                            ))}

                        </select>

                    </label>

                ))}

            </div>

            <div className="evaluation-filter-footer">

                <span role="status">
                    {ragText("Showing")} {shown} {ragText("of")} {rows.length}
                    {' '}{ragText("captured responses")}
                </span>

                <button
                    onClick={() =>
                        onChange({...emptyFilters})
                    }
                >
                    {ragText("Reset filters")}
                </button>

            </div>

            <p className="evaluation-muted">
                Metric status selects responses containing
                at least one matching metric. All metrics of
                selected responses remain visible.
                Dataset and abstention configurations are
                kept separate when calculating comparisons.
            </p>

        </article>
    );
}
