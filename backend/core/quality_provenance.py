"""Owner-scoped recorded quality projections; no inference or application writes."""
from types import MappingProxyType
from math import isfinite
from uuid import UUID
from django.db import transaction
from ai_frameworks.evaluation.models import EvaluationRun, EvaluationMetricResult, QualityJob, QualityDataset, EvaluationResponse
from ai_frameworks.evaluation.quality_contract import SEMANTIC_METRICS, SEMANTIC_PROFILE, cases, digest, summarize, engine_selection
from ai_frameworks.evaluation.quality_execution import compatible, identities
from enterprise_workflows.models import WorkflowRun
from enterprise_workflows import publication
from enterprise_workflows.views import run_data

SCHEMA='ai-quality-provenance-v1'
ENGINES=('custom','langchain','langgraph','llamaindex','langflow')
REGISTRY=MappingProxyType({'historical':'recorded_import','quality':'phase15_job','workflow':'enterprise_provenance'})
class InvalidQuery(ValueError): pass

def catalog():
    return dict(schema=SCHEMA,kinds=dict(REGISTRY),engines=list(ENGINES),metrics=list(SEMANTIC_METRICS),inference=False,pooled_metrics=False,model_attestation=False)

def metric(name,profile,status,score,review=False):
    if name not in SEMANTIC_METRICS or type(profile) is not str or not profile or len(profile)>60:
        return None
    low,high=(-1.000001,1.000001) if name=='answer_relevancy' else (0,1)
    valid=type(score) in (float,int) and low<=score<=high and isfinite(score)
    if status=='success' and valid:
        status='review_required' if review else 'success'
    elif status not in ('failed','undefined','not_applicable') or score is not None:
        status='invalid'
    return dict(name=name,profile=profile,status=status,score=float(score) if status=='success' else None)

def jobs(owner): return QualityJob.objects.filter(owner_sub=owner,dataset__owner_sub=owner)
def summary(owner):
    return dict(schema=SCHEMA,historical_runs=EvaluationRun.objects.filter(owner_sub=owner).count(),historical_responses=EvaluationResponse.objects.filter(run__owner_sub=owner).count(),historical_metrics=EvaluationMetricResult.objects.filter(response__run__owner_sub=owner).count(),quality_jobs=jobs(owner).count(),datasets=QualityDataset.objects.filter(owner_sub=owner).count(),workflows=WorkflowRun.objects.filter(owner_sub=owner,version__workflow__owner_sub=owner).count(),pooled_metrics=False)

def params(query,allowed):
    if set(query)-set(allowed) or any(len(query.getlist(k))!=1 for k in query): raise InvalidQuery()

def integer(value,minimum,maximum):
    if not isinstance(value,str) or not value.isascii() or not value.isdecimal() or len(value)>12: raise InvalidQuery()
    n=int(value)
    if not minimum<=n<=maximum: raise InvalidQuery()
    return n

def evaluations(owner,query):
    params(query,('kind','limit','offset','id'))
    kind=query.get('kind','historical'); limit=integer(query.get('limit','20'),1,50); offset=integer(query.get('offset','0'),0,500)
    ident=query.get('id'); rows=[]
    if kind=='historical':
        qs=EvaluationRun.objects.filter(owner_sub=owner)
        if ident is not None:
            ident=integer(ident,1,999999999999)
            if not qs.filter(pk=ident).exists(): return None
            metrics=EvaluationMetricResult.objects.filter(response__run_id=ident,response__run__owner_sub=owner).order_by('pk').values('metric_name','metric_profile','status','score','execution_metadata','response__engine','response_id')
            for r in metrics[offset:offset+limit+1]:
                meta=r['execution_metadata']; review=not isinstance(meta,dict) or any(meta.get(k,False) is not False for k in ('score_provisional','review_required'))
                m=metric(r['metric_name'],r['metric_profile'],r['status'],r['score'],review)
                rows.append(dict(response_id=r['response_id'],engine=r['response__engine'] if r['response__engine'] in ENGINES else None,metric=m))
        else:
            rows=[dict(id=str(r.pk),created_at=r.created_at.isoformat()) for r in qs.order_by('-created_at','-pk')[offset:offset+limit+1]]
    elif kind=='quality':
        qs=jobs(owner)
        if ident is not None:
            try: ident=UUID(ident)
            except (ValueError,TypeError): raise InvalidQuery()
            job=qs.filter(pk=ident).first()
            if job is None: return None
            if type(job.results) is not list or len(job.results)>50: raise InvalidQuery()
            for r in job.results[offset:offset+limit+1]:
                if type(r) is not dict: continue
                sem=r.get('semantic',[]); checks=r.get('checks',{})
                rows.append(dict(engine=r.get('engine') if r.get('engine') in ENGINES else None,deterministic_status=checks.get('status') if isinstance(checks,dict) and checks.get('status') in ('pass','fail','review') else 'unavailable',metrics=[metric(m.get('name'),m.get('profile'),m.get('status'),m.get('score'),m.get('profile')!=SEMANTIC_PROFILE or any(m.get(k,False) is not False for k in ('score_provisional','review_required'))) for m in sem[:5] if isinstance(m,dict)] if isinstance(sem,list) else []))
        else:
            rows=[dict(id=str(j.pk),dataset_id=str(j.dataset_id),status=j.status if j.status in ('queued','running','completed','cancelled','failed','interrupted') else 'unknown',gate=j.gate.get('status') if isinstance(j.gate,dict) and j.gate.get('status') in ('pass','fail','review') else 'unavailable') for j in qs.order_by('-created_at','-pk')[offset:offset+limit+1]]
    else: raise InvalidQuery()
    return dict(schema=SCHEMA,kind=kind,items=rows[:limit],next_offset=offset+limit if len(rows)>limit and offset+limit<=500 else None,pooled_metrics=False)

def comparison(owner,query):
    params(query,('baseline','candidate'))
    try: a,b=(UUID(query[k]) for k in ('baseline','candidate'))
    except (KeyError,ValueError,TypeError): raise InvalidQuery()
    base=jobs(owner).filter(pk=a).select_related('dataset').first(); job=jobs(owner).filter(pk=b).select_related('dataset').first()
    if base is None or job is None: return None
    result=dict(schema=SCHEMA,compatible=False,reason='incompatible_recorded_configuration',gate=None)
    try:
        if a==b or job.status!='completed' or not compatible(base,job): return result
        cfg=job.configuration; ds=job.dataset
        if cases(ds.cases)!=ds.cases or digest(ds.cases)!=ds.digest or cfg['dataset_digest']!=ds.digest or len(cfg['scope_sha256'])!=64 or 'langflow' in engine_selection(cfg['engines']) or type(cfg['semantic']) is not bool: return result
        expected=identities(ds,cfg)
        for j in (base,job):
            if type(j.results) is not list or len(j.results)!=len(expected) or j.cursor!=len(expected): return result
            if any(any(m.get(k,False) is not False for k in ('score_provisional','review_required')) for r in j.results for m in r.get('semantic',[])): return result
        prior=summarize(base.results,expected,cfg['semantic'])
        if prior['status']!='pass': return result
        gate=summarize(job.results,expected,cfg['semantic'],baseline=base.results)
        if not gate['complete'] or gate['comparison']!='compatible': return result
        # Do not expose case labels, scores of unrelated records, or raw configuration.
        return dict(schema=SCHEMA,compatible=True,reason='same_recorded_dataset_and_configuration',gate=gate['status'],regression_count=len(gate['regressions']),review_count=len(gate['reviews']),latency_warning_count=len(gate['latency_warnings']),current_corpus_verified=False)
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError): return result

@transaction.atomic
def workflow(owner,ident,section):
    run=WorkflowRun.objects.select_for_update().filter(pk=ident,owner_sub=owner,version__workflow__owner_sub=owner).first()
    if run is None: return None
    schema=run.definition.get('schema') if isinstance(run.definition,dict) else None
    result=dict(schema=SCHEMA,id=str(run.pk),workflow_schema=schema if type(schema) is int and 1<=schema<=5 else None,verification='not_available',model_attestation=False)
    if run.status!='completed': return result
    try:
        # Savepoint ensures any DB error in existing verification is rolled back.
        with transaction.atomic():
            publication.lock_workflow_identity(run)
            publication.lock_evidence(owner,run.evidence,run.inputs['document_ids'])
            data=run_data(run,True)
            if data.get('output_unavailable'): raise ValueError()
            if section=='evidence':
                result['sources']=[{k:r[k] for k in ('citation_id','document_id','chunk_index')} for r in data['sources']]
            elif section=='artifact':
                result['artifact']=None
                if schema==5 and data.get('artifact'):
                    result['artifact']={k:data['artifact'][k] for k in ('format','byte_size','sha256')}
            else:
                result['provenance']=data.get('provenance') or None
                result['tool_count']=len(data.get('tool_results',[]))
                ev=data.get('evaluation',{})
                result['literal_evaluation_status']=ev.get('status') if ev.get('status') in ('literal_match','abstained','unsupported') else 'not_available'
            result['verification']='legacy_current_evidence' if schema==1 else 'verified_current_records'
    except Exception:
        return dict(schema=SCHEMA,id=str(run.pk),workflow_schema=result['workflow_schema'],verification='unavailable',model_attestation=False)
    return result
