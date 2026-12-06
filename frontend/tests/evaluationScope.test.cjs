
const test = require('node:test');
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');

const {
    retrievalMetadata,
    abstentionProfile,
    retrievalIdentity,
    datasetFilterKey,
    datasetLabel,
    retrievalDescription,
    legacyRetrievalMetadata,
} = require(
    '../.evaluation-test-build/features/evaluation/evaluationScope.js'
);

const {
    engines,
    comparisonKey,
    comparisonGroups,
    metricAverage,
    summarize,
} = require(
    '../.evaluation-test-build/features/evaluation/evaluationMetrics.js'
);

const {
    emptyFilters,
    filterResponses,
    promptPairs,
    pairedScore,
} = require(
    '../.evaluation-test-build/features/evaluation/evaluationFilterUtils.js'
);

// Synthetic fixtures only. No production data is modified.

let nextId = 1;

function canonicalJson(value) {
    if (Array.isArray(value)) {
        return '[' + value.map(canonicalJson).join(',') + ']';
    }

    if (value !== null && typeof value === 'object') {
        return '{' + Object.keys(value).sort().map(key =>
            JSON.stringify(key) + ':' + canonicalJson(value[key])
        ).join(',') + '}';
    }

    return JSON.stringify(value);
}

function sha256(value) {
    return createHash('sha256')
        .update(canonicalJson(value), 'utf8')
        .digest('hex');
}

function controlledMetadata(
    corpus = 'a',
    ids = [2, 5],
    embeddingModel = 'nomic-embed-text'
) {
    const documents = [
        {
            filename: 'langchain-test.txt',
            chunk_count: 1,
            content_sha256: corpus.repeat(64),
        },
        {
            filename: 'llamaindex-integration-test.txt',
            chunk_count: 1,
            content_sha256: 'c'.repeat(64),
        },
    ];

    const fingerprint = sha256({
        dataset_documents: documents,
        embedding_provider: 'ollama',
        embedding_model: embeddingModel,
    });

    return {
        retrieval_scope_profile: 'document-scoped-v1',
        embedding_provider: 'ollama',
        embedding_model: embeddingModel,
        scope_document_ids: ids,
        dataset_documents: documents,
        dataset_sha256: fingerprint,
    };
}

function ownerWideMetadata() {
    return {
        retrieval_scope_profile: 'owner-wide-v1',
        embedding_provider: 'ollama',
        embedding_model: 'nomic-embed-text',
        scope_document_ids: null,
        dataset_documents: [],
        dataset_sha256: null,
    };
}

function metric(overrides = {}) {
    return {
        metric: 'faithfulness',
        metric_profile: 'local-unified-id-v2',
        judge_model: 'qwen2.5:3b',
        embedding_model: null,
        strictness: null,
        score: 0.8,
        status: 'success',
        duration_seconds: 1,
        execution_metadata: {},
        ...overrides,
    };
}

function row(overrides = {}) {
    return {
        id: nextId++,
        case_id: 'R02-keycloak',
        engine: 'custom',
        prompt_profile: 'grounded-v2',
        provider: 'ollama',
        generation_model: 'llama3.2',
        top_k: 2,
        threshold: 0.15,
        captured_at: '2026-12-05T02:00:00Z',
        quality_profile: 'application-quality-v1',

        retrieval_metadata: controlledMetadata(),

        source_count: 1,
        citation_required: true,

        citation_metrics: {
            citation_present: true,
            citation_count: 1,
            valid_citations: 1,
            invalid_citations: 0,
            valid_citation_occurrences: 1,
            invalid_citation_occurrences: 0,
            citation_validity_rate: 1,
            citation_indices_valid: true,
            cited_source_coverage: 1,
        },

        abstention_metrics: {
            abstention_profile: 'abstention-heuristic-v2',
            answerable: true,
            response_type: 'answer_attempt',
            generation_performed: true,
            false_refusal: false,
            correct_abstention: null,
            potential_unsupported_answer: false,
            abstention_decision_correct: true,
            manual_review_required: false,
            abstention_outcome: 'answer_attempt',
        },

        performance_metrics: {
            total_ms: 1000,
            retrieved_chunks: 1,
            supplied_chunks: 1,
        },

        metrics: {
            faithfulness: metric(),
        },

        ...overrides,
    };
}

function legacyRow() {
    const result = row();

    delete result.retrieval_metadata;

    delete result.abstention_metrics.abstention_profile;

    return result;
}

function originalRow(overrides = {}) {
    return row({
        prompt_profile: 'original-v1',
        ...overrides,
    });
}

// --------------------------------------------------
// Retrieval metadata
// --------------------------------------------------

test('01 - missing metadata uses historical fallback', () => {
    assert.deepEqual(
        retrievalMetadata(legacyRow()),
        legacyRetrievalMetadata()
    );
});

test('02 - missing abstention version uses legacy profile', () => {
    assert.equal(
        abstentionProfile(legacyRow()),
        'legacy-unspecified-v1'
    );
});

test('03 - historical descriptions identify unknown corpus', () => {
    assert.match(
        retrievalDescription(legacyRow()),
        /Dataset not recorded/
    );
});

test('04 - controlled dataset label contains fingerprint', () => {
    const item = row();

    assert.ok(
        datasetLabel(item).includes(
            item.retrieval_metadata.dataset_sha256.slice(0, 12)
        )
    );
});

test('05 - local document IDs do not change corpus identity', () => {
    const a = row({
        retrieval_metadata: controlledMetadata('a', [2, 5]),
    });

    const b = row({
        retrieval_metadata: controlledMetadata('a', [8, 12]),
    });

    assert.deepEqual(
        retrievalIdentity(a),
        retrievalIdentity(b)
    );

    assert.equal(
        datasetFilterKey(a),
        datasetFilterKey(b)
    );
});

// --------------------------------------------------
// Configuration grouping
// --------------------------------------------------

test('06 - all five frameworks remain registered', () => {
    assert.deepEqual(engines, [
        'custom',
        'langchain',
        'langgraph',
        'llamaindex',
        'langflow',
    ]);
});

test('07 - compatible frameworks share one group', () => {
    const rows = engines.map(engine => row({ engine }));

    assert.equal(comparisonGroups(rows).length, 1);

    assert.equal(
        comparisonGroups(rows)[0][1].length,
        5
    );
});

test('08 - three retrieval scope profiles remain separate', () => {
    const rows = [
        legacyRow(),
        row({ retrieval_metadata: ownerWideMetadata() }),
        row(),
    ];

    assert.equal(comparisonGroups(rows).length, 3);
});

test('09 - different dataset fingerprints remain separate', () => {
    const rows = [
        row(),
        row({
            retrieval_metadata: controlledMetadata('b'),
        }),
    ];

    assert.equal(comparisonGroups(rows).length, 2);
});

test('10 - identical corpora with different IDs share a group', () => {
    const rows = [
        row({
            retrieval_metadata: controlledMetadata('a', [2, 5]),
        }),
        row({
            retrieval_metadata: controlledMetadata('a', [8, 12]),
        }),
    ];

    assert.equal(comparisonGroups(rows).length, 1);
});

test('11 - different retrieval embedding models remain separate', () => {
    const rows = [
        row(),
        row({
            retrieval_metadata: controlledMetadata(
                'a',
                [2, 5],
                'another-embedding-model'
            ),
        }),
    ];

    assert.equal(comparisonGroups(rows).length, 2);
});

test('12 - abstention heuristic versions remain separate', () => {
    const a = row({
        retrieval_metadata: ownerWideMetadata(),
    });

    const b = row({
        retrieval_metadata: ownerWideMetadata(),
    });

    b.abstention_metrics.abstention_profile =
        'abstention-heuristic-v1';

    assert.equal(comparisonGroups([a, b]).length, 2);
});

test('13 - different prompt profiles remain separate', () => {
    assert.equal(
        comparisonGroups([row(), originalRow()]).length,
        2
    );
});

test('14 - different top K settings remain separate', () => {
    assert.equal(
        comparisonGroups([row(), row({ top_k: 1 })]).length,
        2
    );
});

test('15 - different thresholds remain separate', () => {
    assert.equal(
        comparisonGroups([row(), row({ threshold: 0.3 })]).length,
        2
    );
});

test('16 - different generation models remain separate', () => {
    assert.equal(
        comparisonGroups([
            row(),
            row({ generation_model: 'another-model' }),
        ]).length,
        2
    );
});

test('17 - different judge models remain separate', () => {
    const a = row();
    const b = row();

    b.metrics.faithfulness.judge_model = 'another-judge';

    assert.equal(comparisonGroups([a, b]).length, 2);
});

test('18 - different metric profiles remain separate', () => {
    const a = row();
    const b = row();

    b.metrics.faithfulness.metric_profile = 'another-profile';

    assert.equal(comparisonGroups([a, b]).length, 2);
});

test('19 - different retry policies remain separate', () => {
    const a = row();
    const b = row();

    b.metrics.faithfulness.execution_metadata.retry_policy =
        'structural-retry';

    assert.equal(comparisonGroups([a, b]).length, 2);
});

test('20 - Langflow workflow prompt remains separate', () => {
    const a = row();

    const b = row({
        engine: 'langflow',
        prompt_profile: 'langflow-workflow-v1',
    });

    assert.equal(comparisonGroups([a, b]).length, 2);
});

test('21 - empty input produces no groups', () => {
    assert.deepEqual(comparisonGroups([]), []);
});

// --------------------------------------------------
// Filtering
// --------------------------------------------------

test('22 - retrieval scope filter selects correct responses', () => {
    const controlled = row();

    const rows = [
        controlled,
        legacyRow(),
        row({ retrieval_metadata: ownerWideMetadata() }),
    ];

    const result = filterResponses(rows, {
        ...emptyFilters,
        scope: 'document-scoped-v1',
    });

    assert.deepEqual(result, [controlled]);
});

test('23 - historical scope filter includes missing metadata', () => {
    const historical = legacyRow();

    const result = filterResponses([historical, row()], {
        ...emptyFilters,
        scope: 'legacy-unspecified-v1',
    });

    assert.deepEqual(result, [historical]);
});

test('24 - dataset filter selects matching fingerprint', () => {
    const a = row();

    const b = row({
        retrieval_metadata: controlledMetadata('b'),
    });

    const result = filterResponses([a, b], {
        ...emptyFilters,
        dataset: datasetFilterKey(a),
    });

    assert.deepEqual(result, [a]);
});

test('25 - abstention filter selects the requested version', () => {
    const a = row();

    const b = row({
        retrieval_metadata: ownerWideMetadata(),
    });

    b.abstention_metrics.abstention_profile =
        'abstention-heuristic-v1';

    const result = filterResponses([a, b], {
        ...emptyFilters,
        abstention: 'abstention-heuristic-v2',
    });

    assert.deepEqual(result, [a]);
});

test('26 - framework and dataset filters combine correctly', () => {
    const a = row({ engine: 'langchain' });

    const rows = [
        a,
        row({ engine: 'custom' }),
        row({
            engine: 'langchain',
            retrieval_metadata: controlledMetadata('b'),
        }),
    ];

    const result = filterResponses(rows, {
        ...emptyFilters,
        engine: 'langchain',
        dataset: datasetFilterKey(a),
    });

    assert.deepEqual(result, [a]);
});

test('27 - resetting filters returns all responses', () => {
    const rows = [legacyRow(), row(), originalRow()];

    assert.deepEqual(
        filterResponses(rows, emptyFilters),
        rows
    );
});

test('28 - metric status filter preserves response semantics', () => {
    const a = row();

    const b = row({
        metrics: {
            faithfulness: metric({
                status: 'undefined',
                score: null,
            }),
        },
    });

    const result = filterResponses([a, b], {
        ...emptyFilters,
        status: 'undefined',
    });

    assert.deepEqual(result, [b]);
});

// --------------------------------------------------
// Prompt comparison
// --------------------------------------------------

test('29 - compatible original and grounded responses pair', () => {
    const result = promptPairs([originalRow(), row()]);

    assert.equal(result.pairs.length, 1);
    assert.equal(result.unmatched, 0);
    assert.equal(result.ambiguous, 0);
});

test('30 - different corpora cannot form prompt pairs', () => {
    const result = promptPairs([
        originalRow(),
        row({
            retrieval_metadata: controlledMetadata('b'),
        }),
    ]);

    assert.equal(result.pairs.length, 0);
    assert.equal(result.unmatched, 2);
});

test('31 - different scope profiles cannot form prompt pairs', () => {
    const result = promptPairs([
        originalRow({
            retrieval_metadata: ownerWideMetadata(),
        }),
        row(),
    ]);

    assert.equal(result.pairs.length, 0);
});

test('32 - different abstention versions cannot form prompt pairs', () => {
    const a = originalRow({
        retrieval_metadata: ownerWideMetadata(),
    });

    const b = row({
        retrieval_metadata: ownerWideMetadata(),
    });

    a.abstention_metrics.abstention_profile =
        'abstention-heuristic-v1';

    assert.equal(promptPairs([a, b]).pairs.length, 0);
});

test('33 - different local IDs still allow prompt pairing', () => {
    const a = originalRow({
        retrieval_metadata: controlledMetadata('a', [2, 5]),
    });

    const b = row({
        retrieval_metadata: controlledMetadata('a', [8, 12]),
    });

    assert.equal(promptPairs([a, b]).pairs.length, 1);
});

test('34 - duplicate prompt observations are ambiguous', () => {
    const result = promptPairs([
        originalRow(),
        originalRow(),
        row(),
    ]);

    assert.equal(result.pairs.length, 0);
    assert.equal(result.ambiguous, 3);
});

test('35 - unrelated Langflow prompt profile is excluded', () => {
    const result = promptPairs([
        originalRow(),
        row(),
        row({
            engine: 'langflow',
            prompt_profile: 'langflow-workflow-v1',
        }),
    ]);

    assert.equal(result.pairs.length, 1);
    assert.equal(result.unmatched, 0);
});

test('36 - different frameworks cannot form prompt pairs', () => {
    const result = promptPairs([
        originalRow({ engine: 'custom' }),
        row({ engine: 'langchain' }),
    ]);

    assert.equal(result.pairs.length, 0);
});

test('37 - prompt-independent key excludes only prompt profile', () => {
    assert.equal(
        comparisonKey(originalRow(), false),
        comparisonKey(row(), false)
    );
});

test('38 - valid prompt score delta is calculated correctly', () => {
    const a = originalRow();
    const b = row();

    a.metrics.faithfulness.score = 0.5;
    b.metrics.faithfulness.score = 0.75;

    assert.deepEqual(
        pairedScore(a, b, 'faithfulness'),
        {
            before: 0.5,
            after: 0.75,
            delta: 0.25,
        }
    );
});

test('39 - undefined prompt scores do not contribute to delta', () => {
    const a = originalRow();
    const b = row();

    b.metrics.faithfulness.status = 'undefined';
    b.metrics.faithfulness.score = null;

    assert.equal(
        pairedScore(a, b, 'faithfulness'),
        null
    );
});

// --------------------------------------------------
// Metric calculations
// --------------------------------------------------

test('40 - undefined scores are not averaged as zero', () => {
    const a = row();

    const b = row({
        metrics: {
            faithfulness: metric({
                score: null,
                status: 'undefined',
            }),
        },
    });

    assert.deepEqual(
        metricAverage([a, b], 'faithfulness'),
        {
            value: 0.8,
            count: 1,
            total: 2,
        }
    );
});

test('41 - valid zero scores are included in the average', () => {
    const a = row();
    const b = row();

    a.metrics.faithfulness.score = 0;
    b.metrics.faithfulness.score = 0.8;

    assert.deepEqual(
        metricAverage([a, b], 'faithfulness'),
        {
            value: 0.4,
            count: 2,
            total: 2,
        }
    );
});

test('42 - no eligible scores produce null instead of zero', () => {
    assert.deepEqual(
        metricAverage([], 'faithfulness'),
        {
            value: null,
            count: 0,
            total: 0,
        }
    );
});

test('43 - quality summaries operate on separate configurations', () => {
    const a = row();
    const b = row({
        retrieval_metadata: controlledMetadata('b'),
    });

    b.abstention_metrics.false_refusal = true;
    b.abstention_metrics.abstention_decision_correct = false;

    const summaries = comparisonGroups([a, b])
        .map(([, members]) => summarize(members));

    assert.equal(summaries.length, 2);

    assert.equal(summaries[0].total, 1);
    assert.equal(summaries[0].falseRefusals, 0);

    assert.equal(summaries[1].total, 1);
    assert.equal(summaries[1].falseRefusals, 1);
});

test('44 - missing metrics do not produce artificial scores', () => {
    assert.deepEqual(
        metricAverage([row()], 'context_recall'),
        {
            value: null,
            count: 0,
            total: 1,
        }
    );
});

test('45 - non-finite scores are excluded', () => {
    const a = row();
    const b = row();

    a.metrics.faithfulness.score = NaN;
    b.metrics.faithfulness.score = Infinity;

    assert.deepEqual(
        metricAverage([a, b], 'faithfulness'),
        {
            value: null,
            count: 0,
            total: 2,
        }
    );
});


// --------------------------------------------------
// Abstention heuristic V3 compatibility
// --------------------------------------------------

function v3Row(overrides = {}) {
    const result = row(overrides);

    result.abstention_metrics.abstention_profile =
        'abstention-heuristic-v3';

    return result;
}

test('46 - V3 abstention profile is recognized', () => {
    const item = v3Row();

    assert.equal(
        abstentionProfile(item),
        'abstention-heuristic-v3'
    );
});

test('47 - controlled V2 and V3 configurations remain separate', () => {
    const v2 = row();
    const v3 = v3Row();

    assert.equal(
        comparisonGroups([v2, v3]).length,
        2
    );

    assert.notEqual(
        comparisonKey(v2),
        comparisonKey(v3)
    );
});

test('48 - compatible V3 frameworks share one group', () => {
    const rows = engines.map(
        engine => v3Row({ engine })
    );

    const groups = comparisonGroups(rows);

    assert.equal(groups.length, 1);
    assert.equal(groups[0][1].length, 5);
});

test('49 - abstention filter independently selects V3', () => {
    const v2 = row();
    const v3 = v3Row();

    const result = filterResponses(
        [v2, v3, legacyRow()],
        {
            ...emptyFilters,
            abstention: 'abstention-heuristic-v3',
        }
    );

    assert.deepEqual(result, [v3]);
});

test('50 - V2 and V3 cannot form comparable prompt pairs', () => {
    const before = originalRow();
    const after = v3Row();

    const result = promptPairs([
        before,
        after,
    ]);

    assert.equal(result.pairs.length, 0);
    assert.equal(result.unmatched, 2);
});

test('51 - matching V3 prompt profiles can form prompt pairs', () => {
    const before = v3Row({
        prompt_profile: 'original-v1',
    });

    const after = v3Row({
        prompt_profile: 'grounded-v2',
    });

    const result = promptPairs([
        before,
        after,
    ]);

    assert.equal(result.pairs.length, 1);
    assert.equal(result.unmatched, 0);
    assert.equal(result.ambiguous, 0);
});

test('52 - V3 retrieval description preserves dataset and profile', () => {
    const item = v3Row();

    const description = retrievalDescription(item);

    assert.ok(
        description.includes(
            'Controlled document scope'
        )
    );

    assert.ok(
        description.includes(
            item.retrieval_metadata
                .dataset_sha256.slice(0, 12)
        )
    );

    assert.ok(
        description.includes(
            'abstention-heuristic-v3'
        )
    );

    assert.ok(
        description.includes(
            'nomic-embed-text'
        )
    );
});

test('53 - V2 and V3 quality results remain independent', () => {
    const v2 = row();
    const v3 = v3Row();

    v2.abstention_metrics.answerable = false;
    v2.abstention_metrics.false_refusal = null;
    v2.abstention_metrics.correct_abstention = false;
    v2.abstention_metrics.abstention_decision_correct =
        false;

    v3.abstention_metrics.answerable = false;
    v3.abstention_metrics.false_refusal = null;
    v3.abstention_metrics.correct_abstention = true;
    v3.abstention_metrics.abstention_decision_correct =
        true;

    const summaries = comparisonGroups([v2, v3])
        .map(([, members]) => ({
            profile: abstentionProfile(members[0]),
            summary: summarize(members),
        }));

    assert.equal(summaries.length, 2);

    const oldResult = summaries.find(
        item => item.profile ===
            'abstention-heuristic-v2'
    );

    const newResult = summaries.find(
        item => item.profile ===
            'abstention-heuristic-v3'
    );

    assert.equal(
        oldResult.summary.correctAbstentions,
        0
    );

    assert.equal(
        newResult.summary.correctAbstentions,
        1
    );

    assert.equal(
        oldResult.summary.correctDecisions,
        0
    );

    assert.equal(
        newResult.summary.correctDecisions,
        1
    );
});
