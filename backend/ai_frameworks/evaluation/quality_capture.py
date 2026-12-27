"""Bounded local capture and optional experimental native RAGAS metrics.

The historical reviewed-manifest evaluator is not used for arbitrary datasets.
Raw benchmark outputs and context are transient, never returned by the job API.
"""
import asyncio
import hashlib
import importlib.metadata
import math
import os
from time import monotonic
from urllib.parse import urlparse
from billiard.exceptions import SoftTimeLimitExceeded

from .quality_contract import (POLICY, SEMANTIC_PROFILE, SEMANTIC_METRICS, digest,
    number, deterministic, metric, engine_selection)


from .grounded_capture import profiles, GROUNDED_PROFILE, GRAPH_PROFILE, FLOW_PROFILE
from .question_intent import effective_question, POLICY as QUESTION_INTENT_POLICY

MAX_CHUNKS = 2000
MAX_CHUNK_CHARS = 65536
MAX_CONTEXT_CHARS = 24000
MAX_METRIC_SECONDS = 75


# The host of a developer computer, and the service of the cloud stack. Both stay on this machine.
LOCAL_MODEL_SERVERS = ('host.docker.internal:11434', 'ollama:11434')


def configuration(engines, semantic):
    from knowledge.embeddings import config
    from .config import JUDGE_MODEL, EMBEDDING_MODEL
    from ai_frameworks.langflow.config import get_langflow_config
    from ai_frameworks.benchmarks.langflow_runner import is_langflow_benchmark_enabled
    engines = engine_selection(engines)
    if type(semantic) is not bool:
        raise ValueError('Invalid semantic option.')
    provider, embed_model = config()
    endpoint = urlparse(os.getenv('OLLAMA_BASE_URL', 'http://host.docker.internal:11434'))
    if (provider != 'ollama' or endpoint.scheme != 'http' or endpoint.netloc not in LOCAL_MODEL_SERVERS
            or endpoint.path not in ('', '/') or endpoint.params or endpoint.query or endpoint.fragment):
        raise ValueError('Local Ollama configuration required.')
    if any(os.getenv(k, 'false').lower() not in ('false','0','') for k in (
        'RAG_LANGSMITH_ENABLED', 'RAG_LANGFUSE_ENABLED', 'LANGSMITH_TRACING', 'LANGCHAIN_TRACING_V2')):
        raise ValueError('External tracing must be disabled for evaluation.')
    top_k = int(os.getenv('RAG_TOP_K','2'))
    threshold = float(os.getenv('RAG_MIN_SIMILARITY','0.15'))
    if not 1 <= top_k <= 20 or not number(threshold, low=-1, high=1):
        raise ValueError('Invalid retrieval configuration.')
    result = dict(policy=POLICY, engines=engines, provider='ollama', generation_model=os.getenv('OLLAMA_CHAT_MODEL','llama3.2'),
        embedding_model=embed_model, top_k=top_k, threshold=threshold, semantic=semantic,
        metric_profile=SEMANTIC_PROFILE if semantic else None, judge_model=JUDGE_MODEL if semantic else None,
        judge_embedding=EMBEDDING_MODEL if semantic else None,
        ragas_version=importlib.metadata.version('ragas') if semantic else None,
        langflow=None, prompt_profile='phase15-per-engine-v5', engine_prompt_profiles=profiles(engines),
        question_intent_policy=QUESTION_INTENT_POLICY)
    if 'langflow' in engines:
        if not is_langflow_benchmark_enabled():
            raise ValueError('Langflow benchmarking not enabled.')
        lf = get_langflow_config(rag=True)
        # Flow identity, not a claim that the remote flow or model is immutable.
        result['langflow'] = {'flow_id':lf.flow_id, 'timeout_seconds':lf.timeout_seconds,
                              'model_label':'llama3.2:latest', 'attested':False}
    return result


def snapshot(owner, document_ids, config):
    """Hash bounded, currently authorized corpus contents and embedding bytes.

    Does not copy source text or embeddings into the job configuration.
    Rejects incomplete, changed or oversized corpora. This is a point-in-time
    check rather than a lock on ingestion or a cryptographic model attestation.
    """
    from knowledge.document_scope import validate_document_scope, apply_document_scope
    from knowledge.models import KnowledgeChunk, KnowledgeDocument
    provider, model = config['provider'], config['embedding_model']
    validate_document_scope(owner, document_ids, provider, model)
    documents = list(KnowledgeDocument.objects.filter(owner_sub=owner, pk__in=document_ids,
        status='ready', embedding_provider=provider, embedding_model=model).order_by('pk').values_list(
        'pk','filename','byte_size','chunk_count','ingestion_engine','chunking_strategy'))
    if len(documents) != len(document_ids):
        raise ValueError('Document scope unavailable.')
    chunks = apply_document_scope(KnowledgeChunk.objects.all(), owner, document_ids, provider, model)
    if chunks.count() > MAX_CHUNKS:
        raise ValueError('Evaluation corpus exceeds chunk limit.')
    h = hashlib.sha256(digest(documents).encode('ascii'))
    seen = dict.fromkeys(document_ids, 0)
    for i, (doc, index, page, text, metadata, embedding) in enumerate(chunks.order_by('document_id','index').values_list(
        'document_id','index','page','text','chunk_metadata','embedding').iterator(chunk_size=16)):
        if i >= MAX_CHUNKS or len(text) > MAX_CHUNK_CHARS or embedding is None or not 1 <= len(embedding) <= 4096:
            raise ValueError('Invalid corpus chunk.')
        values = [float(v) for v in embedding]
        h.update(digest([doc,index,page,text,metadata,values]).encode('ascii'))
        seen[doc] += 1
    if any(seen[d[0]] != d[3] or seen[d[0]] == 0 for d in documents):
        raise ValueError('Incomplete corpus.')
    return h.hexdigest()


def bind_configuration(owner, dataset, engines, semantic):
    config = configuration(engines, semantic)
    config['dataset_digest'] = dataset.digest
    config['scope_sha256'] = snapshot(owner, sorted({d for c in dataset.cases for d in c['document_ids']}), config)
    return config


def check_configuration(owner, dataset, expected):
    if bind_configuration(owner, dataset, expected['engines'], expected['semantic']) != expected:
        raise ValueError('Evaluation configuration or corpus changed.')


async def semantic_scores(case, answer, contexts):
    """Explicitly experimental native RAGAS; do not reuse controlled score profiles."""
    if case['expected_behavior'] == 'abstain':
        return [metric(name,'not_applicable') for name in SEMANTIC_METRICS]
    os.environ['RAGAS_DO_NOT_TRACK'] = 'true'
    from .config import JUDGE_MODEL, EMBEDDING_MODEL, OLLAMA_BASE_URL
    from core.ai_resources import local_call
    import httpx
    import instructor
    from openai import AsyncOpenAI
    from ragas.llms import llm_factory
    from ragas.embeddings.base import embedding_factory
    from ragas.metrics.collections import ContextPrecision, ContextRecall, Faithfulness, FactualCorrectness, AnswerRelevancy
    rows = []
    async with AsyncOpenAI(api_key='ollama', base_url=OLLAMA_BASE_URL, timeout=MAX_METRIC_SECONDS,
            max_retries=0, http_client=httpx.AsyncClient(trust_env=False, follow_redirects=False)) as client:
        judge = llm_factory(JUDGE_MODEL, provider='openai', client=client, adapter='instructor',
            mode=instructor.Mode.JSON_SCHEMA, temperature=0.0, max_tokens=1024)
        embedding = embedding_factory('openai', model=EMBEDDING_MODEL, client=client, interface='modern')
        for name in SEMANTIC_METRICS:
            started = monotonic()
            try:
                if name in ('context_precision','context_recall'):
                    if not contexts:
                        row = metric(name,'success',0.0) if name == 'context_recall' else metric(name,'not_applicable')
                        rows.append(dict(row, duration_ms=0, score_origin='empty_retrieval')); continue
                    obj = (ContextPrecision if name == 'context_precision' else ContextRecall)(llm=judge)
                    args = dict(user_input=case['question'], reference=case['reference'], retrieved_contexts=contexts)
                elif not answer.strip() or (name == 'faithfulness' and not contexts):
                    rows.append(dict(metric(name,'not_applicable'), duration_ms=0)); continue
                elif name == 'faithfulness':
                    obj = Faithfulness(llm=judge)
                    args = dict(user_input=case['question'], response=answer, retrieved_contexts=contexts)
                elif name == 'factual_correctness':
                    obj = FactualCorrectness(llm=judge, mode='f1', atomicity='high', coverage='high')
                    args = dict(response=answer, reference=case['reference'])
                else:
                    obj = AnswerRelevancy(llm=judge, embeddings=embedding, strictness=3)
                    args = dict(user_input=case['question'], response=answer)
                # The SDK has no Phase 13 admission wrapper; acquire the same
                # cross-process inference slot around the entire metric operation.
                with local_call():
                    value = await asyncio.wait_for(obj.ascore(**args), MAX_METRIC_SECONDS)
                score = float(value.value)
                row = metric(name,'undefined') if not math.isfinite(score) else metric(name,'success',score)
            except SoftTimeLimitExceeded:
                raise
            except (TimeoutError, httpx.TimeoutException):
                # The local server may still be processing an uncertain request.
                rows.append(dict(metric(name,'failed'), duration_ms=round((monotonic()-started)*1000,3)))
                rows.extend(metric(n,'failed') for n in SEMANTIC_METRICS[len(rows):])
                return rows
            except Exception:
                # No raw judge outputs, exception messages, or partial scores.
                row = metric(name,'failed')
            rows.append(dict(row, duration_ms=round((monotonic()-started)*1000,3)))
    return rows


def capture(owner, case, engine, config):
    from ai_frameworks.benchmarks.runner import _run_benchmark
    from ai_frameworks.langgraph_agent.security import safe_text
    started = monotonic()
    profile = config['engine_prompt_profiles'][engine]
    question, intent_status = effective_question(case['question'])
    result = _run_benchmark(question, owner, engine, provider='ollama',
                           capture_context=True, document_ids=case['document_ids'],
                           grounded=profile in (GROUNDED_PROFILE, GRAPH_PROFILE, FLOW_PROFILE))
    capture_ms = round((monotonic()-started)*1000,3)
    if result['engine'] != engine or result['provider'] != 'ollama':
        raise ValueError('Unexpected capture identity.')
    expected_model = config['langflow']['model_label'] if engine == 'langflow' else config['generation_model']
    if result['model'] != expected_model:
        raise ValueError('Unexpected generation model.')
    answer, sources, contexts = result['answer'], result['sources'], result['retrieved_contexts']
    if (type(sources) is not list or len(sources)>20 or type(contexts) is not list
            or len(contexts) != len(sources) or any(type(c) is not str or len(c)>MAX_CONTEXT_CHARS for c in contexts)
            or sum(map(len,contexts)) > MAX_CONTEXT_CHARS):
        raise ValueError('Invalid bounded capture.')
    if any(type(s.get('document_id')) is not int or s['document_id'] not in case['document_ids'] for s in sources):
        raise ValueError('Capture escaped document scope.')
    # Existing security checks reject known credentials/controls before sending
    # data to a judge. No raw generated output is persisted by this subsystem.
    safe_text(answer,16000,minimum=0)
    for context in contexts: safe_text(context, MAX_CONTEXT_CHARS,minimum=0)
    checks = deterministic(case,answer,len(sources),result['generation_performed'])
    sem = []
    if config['semantic']:
        try:
            sem = asyncio.run(semantic_scores(case,answer,contexts))
        except SoftTimeLimitExceeded:
            raise
        except Exception:
            sem = [metric(name,'failed') for name in SEMANTIC_METRICS]
    measures = {k: v for k,v in result['metrics'].items() if k in (
        'retrieval_ms','generation_ms','total_ms','first_token_ms','end_to_end_first_token_ms','retrieved_chunks','supplied_chunks','graph_nodes')
        and (v is None or number(v))}
    return dict(case_id=case['case_id'], engine=engine, status='success', model=expected_model,
        expected_behavior=case['expected_behavior'], checks=checks, semantic=sem,
        prompt_profile=profile, grounding_status=result.get('grounding_status'),
        question_intent_status=intent_status,
        capture_ms=capture_ms, measurements=measures,
        total_ms=round((monotonic()-started)*1000,3), context_digests=[digest(c) for c in contexts])
