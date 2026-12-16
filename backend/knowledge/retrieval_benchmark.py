"""Bounded, local-only benchmark using the authenticated lab's retrieval implementation.
Operator supplies an explicit owner and scope. No generation or database writes.
"""
import hashlib
import json
from datetime import datetime, timezone
from .comparison import normalize_request, compare_retrieval, PROFILES
from .retrieval_metrics import score_ranking, summarize
from .keyword_query import KEYWORD_POLICY


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def normalize_dataset(data):
    if type(data) is not dict or set(data) != {'document_ids','settings','cases'}:
        raise ValueError('Dataset requires document_ids, settings and cases.')
    settings = data['settings']
    if type(settings) is not dict or set(settings)-{'metadata_filters','top_k','adaptive','score_gap','max_chars'}:
        raise ValueError('Invalid benchmark settings.')
    if data['document_ids'] is None:
        raise ValueError('Explicit document scope required.')
    base = normalize_request(dict(settings, question='benchmark', document_ids=data['document_ids']))
    cases = data['cases']
    if type(cases) is not list or not 1 <= len(cases) <= 20:
        raise ValueError('Select 1-20 cases.')
    normalized, seen = [], set()
    for c in cases:
        if type(c) is not dict or not {'id','question','relevant_chunk_ids'} <= set(c) or set(c)-{'id','question','relevant_chunk_ids','answer','expected_grounding'}:
            raise ValueError('Invalid benchmark case.')
        name = c['id']
        if type(name) is not str or not 1<=len(name)<=80 or name in seen:
            raise ValueError('Invalid or duplicate case ID.')
        seen.add(name)
        labels = c['relevant_chunk_ids']
        if type(labels) is not list or len(labels)>500 or any(type(i) is not int or not 1<=i<=9223372036854775807 for i in labels) or len(set(labels))!=len(labels):
            raise ValueError('Invalid relevance labels.')
        options = normalize_request(dict(base, question=c['question'], answer=c.get('answer','')))
        expected = c.get('expected_grounding')
        if expected not in (None,'literal_match','partial','unverified','abstained') or (expected is not None and not options['answer']):
            raise ValueError('Invalid grounding expectation.')
        normalized.append(dict(id=name, question=options['question'], relevant_chunk_ids=sorted(labels), answer=options['answer'], expected_grounding=expected))
    return dict(document_ids=base['document_ids'], settings={k:base[k] for k in settings.keys() | {'top_k','adaptive','score_gap','max_chars','metadata_filters'}}, cases=normalized)


def corpus_snapshot(owner, dataset, provider, model):
    from .document_scope import apply_document_scope
    from .metadata_filters import apply_metadata_filters
    from .models import KnowledgeChunk
    base = apply_document_scope(KnowledgeChunk.objects.all(), owner, dataset['document_ids'], provider, model)
    base = apply_metadata_filters(base, dataset['settings']['metadata_filters'])
    digest = hashlib.sha256(); ids = set()
    for row in base.select_related('document').order_by('pk').iterator(chunk_size=50):
        if len(ids)>=5000 or len(row.text)>100000:
            raise ValueError('Benchmark corpus exceeds limits.')
        ids.add(row.pk)
        record = [row.pk,row.document_id,row.document.filename,row.index,row.page,row.text,row.chunk_metadata, row.document.chunking_strategy,row.document.ingestion_engine,[float(x) for x in row.embedding]]
        digest.update(fingerprint(record).encode())
    return ids, digest.hexdigest()


def run_benchmark(data, owner, repeats=3):
    from .embeddings import config
    if type(repeats) is not int or not 1<=repeats<=5:
        raise ValueError('Repeats must be 1-5.')
    if not isinstance(owner,str) or not owner.strip() or len(owner)>120:
        raise ValueError('Invalid owner.')
    dataset = normalize_dataset(data)
    provider, model = config()
    if provider!='ollama':
        raise ValueError('Local Ollama required.')
    eligible, corpus = corpus_snapshot(owner,dataset,provider,model)
    if any(not set(c['relevant_chunk_ids'])<=eligible for c in dataset['cases']):
        raise ValueError('Relevance labels outside eligible corpus.')
    observations=[]
    for repeat in range(repeats):
        for index, case in enumerate(dataset['cases']):
            offset=(repeat+index)%3
            order=list(PROFILES[offset:]+PROFILES[:offset])
            result=compare_retrieval(dict(dataset['settings'],document_ids=dataset['document_ids'],question=case['question'],answer=case['answer'],profiles=order),owner)
            if result['embedding_model']!=model or result['provider']!=provider:
                raise ValueError('Embedding configuration changed.')
            for r in result['results']:
                ranked=[e['chunk_id'] for e in r['evidence']]
                if not set(ranked)<=eligible:
                    raise ValueError('Evidence outside benchmark corpus.')
                metrics=score_ranking(ranked,case['relevant_chunk_ids'],dataset['settings']['top_k'])
                g=r['grounding']; claims=g.get('claims',[]) if g else []
                diagnostics=r['query_diagnostics']
                observations.append(dict(metrics,case_id=case['id'],repeat=repeat+1,profile=r['profile'],execution_order=order,
                    retrieval_ms=r['retrieval_ms'],selected_count=r['selected_count'],retained_count=r['retained_count'],
                    ranked_chunk_ids=ranked,relevant_chunk_ids=case['relevant_chunk_ids'],
                    planned_query_count=len(r['planned_queries']),candidate_count=r['candidate_count'],
                    raw_candidate_count=r['raw_candidate_count'],
                    original_chars=r['original_chars'],context_chars=r['context_chars'],
                    context_reduction=1-r['context_chars']/r['original_chars'] if r['original_chars'] else None,
                    keyword_hit_rate=sum(d['keyword_count']>0 for d in diagnostics)/len(diagnostics) if diagnostics else None,
                    lexical_sufficient=r.get('lexical_sufficient'),
                    sufficiency_correct=(r['lexical_sufficient']==bool(case['relevant_chunk_ids'])) if r.get('lexical_sufficient') is not None else None,
                    grounding_status=g['status'] if g else None,
                    grounding_correct=(g['status']==case['expected_grounding']) if g and case['expected_grounding'] is not None else None,
                    citation_validity=sum(c['citation_valid'] for c in claims)/len(claims) if claims else None,
                    citation_coverage=g.get('citation_coverage') if g else None))
    if corpus_snapshot(owner,dataset,provider,model)!=(eligible,corpus) or config()!=(provider,model):
        raise ValueError('Corpus or embedding configuration changed during benchmark.')
    return dict(version='retrieval-benchmark-v1',keyword_policy=KEYWORD_POLICY,provider=provider,embedding_model=model,
                completed_at=datetime.now(timezone.utc).isoformat(),metric_policy='binary-retained-chunks-v1', sufficiency_policy='lexical-all-content-terms-v1',
                retrieval_policy='retrieval-comparison-v1',document_ids=dataset['document_ids'],
                dataset_fingerprint=fingerprint(dataset),corpus_fingerprint=corpus,settings=dataset['settings'],
                repeats=repeats,case_count=len(dataset['cases']),corpus_chunk_count=len(eligible),
                summaries={p:summarize([r for r in observations if r['profile']==p]) for p in PROFILES},observations=observations)
