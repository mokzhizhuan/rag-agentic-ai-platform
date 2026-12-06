"""Offline controlled evaluator; never used by the production API."""
import asyncio
import hashlib
import json
import math
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

from .application_evaluator import load_capture_records
from .answer_claim_extraction_v2 import (
    ANSWER_EXTRACTION_PROFILE_V2, build_answer_decomposer_v2,
    extract_answer_claims_v2,
)
from .answer_faithfulness import FAITHFULNESS_PROFILE, evaluate_answer_faithfulness
from .answer_factual_correctness import (
    FACTUAL_CORRECTNESS_PROFILE, evaluate_reviewed_factual_correctness,
    validate_extraction,
)
from .reference_recall_integrated import (
    INTEGRATED_RECALL_PROFILE, evaluate_reviewed_recall, validate_manifest_identity,
)
from .reference_recall_retry import RETRY_PROFILE
from .reviewed_reference_claims import load_approved_manifest, resolve_reviewed_claims
from .scope_metadata import validate_capture_scope
from .config import JUDGE_MODEL, OLLAMA_BASE_URL, EMBEDDING_MODEL, EVALUATION_TIMEOUT
from .judge_calibration_dataset import BASELINE_CAPTURE_SHA256

PROFILE = 'controlled-integrated-evaluator-v1'
PROFILES = {
    'context_precision': 'ragas-native-v1',
    'context_recall': INTEGRATED_RECALL_PROFILE,
    'faithfulness': FAITHFULNESS_PROFILE,
    'factual_correctness': FACTUAL_CORRECTNESS_PROFILE,
    'answer_relevancy': 'ragas-native-v1',
}
ENGINES = {'custom', 'langchain', 'langgraph', 'llamaindex', 'langflow'}
PILOT_KEYS = {('R01-framework-comparison', e) for e in ENGINES} | {
    ('R05-embeddings', 'langflow'), ('R06-secret-management', 'custom'),
    ('R09-unanswerable', 'custom'), ('R10-textnode', 'custom'),
}
REFUSAL_KEYS = {('R01-framework-comparison', e) for e in ('langgraph', 'llamaindex')}
REFUSAL_HASH = '1efbb105eacc09851b71cf0a3c880dbb60aa7069c90bb8192dffee8e960c3970'


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def prepare_workload(capture_path, manifest_path, mode='pilot'):
    if mode not in ('pilot', 'full'):
        raise ValueError('Unsupported workload mode.')
    if hashlib.sha256(Path(capture_path).read_bytes()).hexdigest() != BASELINE_CAPTURE_SHA256:
        raise ValueError('Frozen capture identity mismatch.')
    manifest = load_approved_manifest(capture_path, manifest_path)
    validate_manifest_identity(manifest)
    records = load_capture_records(capture_path)
    expected = {(c['case_id'], e) for c in manifest['cases'] for e in ENGINES}
    keys = {(r['case_id'], r['engine']) for r in records}
    if len(records) != 50 or len(expected) != 50 or keys != expected:
        raise ValueError('Unexpected capture identities.')
    for r in records:
        if type(r['answerable']) is not bool or not isinstance(r['response'], str):
            raise ValueError('Invalid capture fields.')
        resolve_reviewed_claims(manifest, case_id=r['case_id'], reference=r['reference'], answerable=r['answerable'])
        if validate_capture_scope(r)['retrieval_scope_profile'] != 'document-scoped-v1':
            raise ValueError('Controlled document scope required.')
        if (r['case_id'], r['engine']) in REFUSAL_KEYS and sha(r['response']) != REFUSAL_HASH:
            raise ValueError('Reviewed refusal identity mismatch.')
    return manifest, [r for r in records if mode == 'full' or (r['case_id'], r['engine']) in PILOT_KEYS]


def validate_outcome(result, name):
    if result['status'] not in ('success', 'undefined', 'not_applicable', 'failed'):
        raise ValueError('Invalid metric status.')
    score = result['score']
    if result['status'] == 'success':
        low, high = (-1.000001, 1.000001) if name == 'answer_relevancy' else (0, 1)
        if type(score) not in (int, float) or not math.isfinite(score) or not low <= score <= high:
            raise ValueError('Invalid metric score.')
    elif score is not None:
        raise ValueError('Non-success score must be null.')


async def evaluate_record(record, manifest, *, judge, decomposer, precision_metric, relevancy_metric):
    """Return one shared extraction audit and five independent metric rows."""
    key = (record['case_id'], record['engine'])
    response = record['response']
    answerable = record['answerable']
    contexts = record['retrieved_contexts']
    references = resolve_reviewed_claims(manifest, case_id=key[0], reference=record['reference'], answerable=answerable)
    identity = {k: record[k] for k in ('case_id', 'engine', 'prompt_profile', 'top_k', 'threshold', 'captured_at', 'context_sha256')}
    identity.update(generation_model=record['model'], retrieval_metadata=validate_capture_scope(record),
                    response_sha256=sha(response), capture_sha256=BASELINE_CAPTURE_SHA256,
                    manifest_sha256=manifest['manifest_sha256'], evaluator_profile=PROFILE, judge_model=JUDGE_MODEL)
    extraction = None
    extraction_error = None
    extraction_start = perf_counter()
    if answerable:
        try:
            extraction = await asyncio.wait_for(extract_answer_claims_v2(decomposer=decomposer, response=response), EVALUATION_TIMEOUT)
            validate_extraction(extraction)
            if extraction['profile'] != ANSWER_EXTRACTION_PROFILE_V2:
                raise ValueError('Unexpected extraction profile.')
            if (extraction['status'] == 'not_applicable') != (not response.strip()):
                raise ValueError('Extraction response status mismatch.')
            if key in REFUSAL_KEYS and (sha(response) != REFUSAL_HASH or extraction['status'] != 'no_claims'):
                raise ValueError('Reviewed refusal conflicts with extraction.')
        except Exception as exc:
            extraction_error = type(exc).__name__
            extraction = None
    audit = {**identity, 'extraction': extraction, 'status': 'failed' if extraction_error else ('success' if answerable else 'not_applicable'),
             'error_type': extraction_error, 'duration_seconds': round(perf_counter()-extraction_start, 3)}
    rows = []
    for name, profile in PROFILES.items():
        native = name in ('context_precision', 'answer_relevancy')
        row = {**identity, 'metric': name, 'metric_profile': profile, 'status': 'not_applicable', 'score': None,
               'retry_policy': 'disabled' if native else RETRY_PROFILE, 'score_provisional': False,
               'review_required': False, 'logical_calls': 0, 'total_attempts': 0, 'validation_failure_count': 0,
               'recovered_claims': 0, 'error_type': None, 'reason': None,
               'embedding_model': EMBEDDING_MODEL if name == 'answer_relevancy' else None,
               'strictness': 3 if name == 'answer_relevancy' else None,
               'score_origin': None}
        start = perf_counter()
        try:
            if not answerable:
                row['reason'] = 'Unanswerable reference; evaluate abstention separately.'
            elif name == 'context_precision' and not contexts:
                row['reason'] = 'No retrieved passages to rank.'
            elif name == 'answer_relevancy' and not response.strip():
                row['reason'] = 'No generated response.'
            elif native:
                if name == 'context_precision':
                    operation = precision_metric.ascore(user_input=record['question'], reference=record['reference'], retrieved_contexts=contexts)
                else:
                    operation = relevancy_metric.ascore(user_input=record['question'], response=response)
                row.update(logical_calls=1, total_attempts=1)
                value = await asyncio.wait_for(operation, EVALUATION_TIMEOUT)
                row.update(status='success', score=float(value.value), score_origin='ragas')
            elif name == 'context_recall':
                value = await asyncio.wait_for(evaluate_reviewed_recall(llm=judge, manifest=manifest, record=record), EVALUATION_TIMEOUT * max(1, 2*len(references)))
                if value['profile'] != profile:
                    raise ValueError('Unexpected recall profile.')
                row.update(value)
                row['score_origin'] = 'claim-verification' if contexts else 'deterministic-empty-retrieval'
            elif extraction_error:
                row.update(status='failed', error_type=extraction_error, reason='Shared extraction failed.', logical_calls=None, total_attempts=None, validation_failure_count=None, recovered_claims=None)
            else:
                count = extraction['claim_count']
                if name == 'faithfulness':
                    operation = evaluate_answer_faithfulness(llm=judge, extraction=extraction, retrieved_contexts=contexts, answerable=answerable)
                else:
                    operation = evaluate_reviewed_factual_correctness(llm=judge, manifest=manifest, record=record, extraction=extraction, confirmed_refusal=key in REFUSAL_KEYS)
                value = await asyncio.wait_for(operation, EVALUATION_TIMEOUT * max(1, 2*(count+len(references))))
                if value['profile'] != profile:
                    raise ValueError('Unexpected answer metric profile.')
                row.update(value)
                if row['status'] == 'success':
                    row['score_origin'] = 'deterministic-confirmed-refusal' if value.get('confirmed_refusal') else 'claim-verification'
            validate_outcome(row, name)
        except Exception as exc:
            row.update(status='failed', score=None, error_type=type(exc).__name__, score_origin=None,
                       logical_calls=None, total_attempts=None, validation_failure_count=None, recovered_claims=None)
            # Never publish partial classifications or scores as completed.
            for field in ('classifications', 'precision_classifications', 'recall_classifications', 'precision', 'recall'):
                row.pop(field, None)
        row['duration_seconds'] = round(perf_counter()-start, 3)
        rows.append(row)
    return audit, rows


def emit(marker, row):
    print(marker + ':', json.dumps(row, ensure_ascii=True, allow_nan=False), flush=True)


async def evaluate_integrated(capture_path, manifest_path, mode='pilot'):
    for name in ('RAGAS_DO_NOT_TRACK',):
        os.environ[name] = 'true'
    for name in ('LANGSMITH_TRACING', 'LANGCHAIN_TRACING_V2', 'RAG_LANGSMITH_ENABLED', 'RAG_LANGFUSE_ENABLED'):
        os.environ[name] = 'false'
    if JUDGE_MODEL != 'qwen2.5:3b' or OLLAMA_BASE_URL.rstrip('/') != 'http://host.docker.internal:11434/v1':
        raise RuntimeError('Selected local judge required.')
    manifest, records = prepare_workload(capture_path, manifest_path, mode)
    import instructor
    from openai import AsyncOpenAI
    from ragas.llms import llm_factory
    from ragas.metrics.collections import ContextPrecision, AnswerRelevancy
    from ragas.embeddings.base import embedding_factory
    counts = Counter()
    extraction_counts = Counter()
    async with AsyncOpenAI(api_key='ollama', base_url=OLLAMA_BASE_URL, timeout=EVALUATION_TIMEOUT, max_retries=0) as client:
        judge = llm_factory(JUDGE_MODEL, provider='openai', client=client, adapter='instructor', mode=instructor.Mode.JSON_SCHEMA, temperature=0.0, max_tokens=1024)
        decomposer = build_answer_decomposer_v2(judge)
        precision = ContextPrecision(llm=judge)
        embeddings = embedding_factory('openai', model=EMBEDDING_MODEL, client=client, interface='modern')
        relevancy = AnswerRelevancy(llm=judge, embeddings=embeddings, strictness=3)
        for record in records:
            audit, rows = await evaluate_record(record, manifest, judge=judge, decomposer=decomposer, precision_metric=precision, relevancy_metric=relevancy)
            extraction_counts[audit['status']] += 1
            emit('INTEGRATED_EXTRACTION_JSON', audit)
            for row in rows:
                counts[row['status']] += 1
                emit('INTEGRATED_METRIC_JSON', row)
    emit('INTEGRATED_SUMMARY_JSON', {'profile': PROFILE, 'mode': mode, 'capture_count': len(records), 'metric_count': sum(counts.values()), 'statuses': dict(counts), 'extraction_statuses': dict(extraction_counts), 'metric_profiles': PROFILES})
    if counts['failed'] or extraction_counts['failed']:
        raise RuntimeError('Integrated evaluation contains failures; preserve diagnostic artifact.')


def run_integrated(capture_path, manifest_path, mode='pilot'):
    asyncio.run(evaluate_integrated(capture_path, manifest_path, mode))
