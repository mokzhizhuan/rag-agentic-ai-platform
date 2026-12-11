"""Owner-scoped, read-only lifecycle projection. Never returns content or raw errors."""
from dataclasses import dataclass
from datetime import timedelta
from types import MappingProxyType
from uuid import UUID
import re
from django.apps import apps
from django.db.models import Case, CharField, Count, F, IntegerField, Value, When
from django.utils import timezone
from django.utils.dateparse import parse_datetime

SCHEMA = 'ai-lifecycle-v1'
STATES = ('queued','running','awaiting_approval','approved','completed','failed','cancelled','interrupted','expired','rejected','unknown')
ACTIVE = frozenset(('queued','running','awaiting_approval','approved'))
TERMINAL = frozenset(STATES) - ACTIVE - {'unknown'}
MAX_LIMIT = 50
MAX_OFFSET = 500
MAX_DAYS = 366

@dataclass(frozen=True)
class Adapter:
    model: str
    owner: str
    status_pairs: tuple
    fields: tuple

COMMON = ('pk','status','created_at')
RUN = COMMON + ('updated_at','finished_at','cancel_requested','error_code')
RUN_MAP = tuple((s,s) for s in ('queued','running','awaiting_approval','completed','failed','cancelled','interrupted'))
REGISTRY = MappingProxyType({
    'workflow': Adapter('enterprise_workflows.WorkflowRun','owner_sub',RUN_MAP,RUN+('cursor','activity_name','activity_version')),
    'generation': Adapter('artifacts.GenerationJob','owner_sub',tuple((s,s) for s in ('queued','running','completed','failed','cancelled')),COMMON+('started_at','finished_at','cancel_requested','percent')),
    'agent': Adapter('chat.AgentRun','owner_sub',RUN_MAP,RUN),
    'quality': Adapter('evaluation.QualityJob','owner_sub',RUN_MAP,RUN+('cursor',)),
    'approval': Adapter('chat.AgentApproval','run__owner_sub',(('pending','awaiting_approval'),('approved','approved'),('consumed','completed'),('expired','expired'),('rejected','rejected'),('cancelled','cancelled')),COMMON+('decided_at','consumed_at','expires_at','run_id')),
    'ingestion': Adapter('knowledge.KnowledgeDocument','owner_sub',(('processing','running'),('ready','completed'),('failed','failed')),COMMON),
})
SAFE_EVENTS = frozenset(STATES + ('step_completed','tool_completed','artifact_queued','artifact_completed','artifact_skipped','security_denied','consumed','pending','ready','processing'))
SAFE_ERRORS = MappingProxyType({'deadline_expired':'timeout','approval_expired':'timeout','uncertain_execution':'interrupted','retrieval_evidence_changed':'authorization_or_integrity','item_failed':'execution_failed'})

class InvalidQuery(ValueError): pass


def catalog():
    return dict(schema=SCHEMA, scope='owner_metadata_only', read_only=True,
                kinds=list(REGISTRY), statuses=list(STATES), max_limit=MAX_LIMIT,
                max_offset=MAX_OFFSET, max_days=MAX_DAYS, default_days=30,
                resource_attribution=False, snapshot_consistency=False)


def normalize(kind, status):
    return dict(REGISTRY[kind].status_pairs).get(status,'unknown')


def owner_query(kind, owner):
    if type(owner) is not str or not owner or owner != owner.strip() or len(owner)>120:
        raise InvalidQuery('Invalid identity.')
    spec = REGISTRY[kind]
    q = apps.get_model(spec.model).objects.filter(**{spec.owner:owner})
    if kind == 'workflow':
        # Only reveal the owner-authored name/version of a same-owner related
        # workflow. A corrupted cross-owner relation must not expose metadata.
        # Join in the existing query rather than polling or querying per row.
        q = q.annotate(
            activity_name=Case(
                When(version__workflow__owner_sub=F('owner_sub'), then=F('version__workflow__name')),
                default=Value(''), output_field=CharField(max_length=100)),
            activity_version=Case(
                When(version__workflow__owner_sub=F('owner_sub'), then=F('version__number')),
                default=Value(None), output_field=IntegerField()),
        )
    return q


def parse_time(value):
    if type(value) is not str or len(value)>40: raise InvalidQuery('Invalid timestamp.')
    try: dt=parse_datetime(value)
    except (ValueError,TypeError,OverflowError): raise InvalidQuery('Invalid timestamp.') from None
    if dt is None or timezone.is_naive(dt): raise InvalidQuery('Timezone-aware timestamp required.')
    return dt


def number(value, low, high):
    if not re.fullmatch(r'[0-9]{1,4}',value): raise InvalidQuery('Invalid pagination.')
    n=int(value)
    if not low<=n<=high: raise InvalidQuery('Pagination out of range.')
    return n


def filters(params, pagination=False, now=None):
    allowed={'kind','status','from','to'} | ({'limit','offset'} if pagination else set())
    if set(params)-allowed or any(len(params.getlist(k))!=1 for k in params): raise InvalidQuery('Unknown or repeated filter.')
    kind=params.get('kind'); status=params.get('status')
    if kind is not None and kind not in REGISTRY: raise InvalidQuery('Invalid kind.')
    if status is not None and status not in STATES: raise InvalidQuery('Invalid status.')
    now=now or timezone.now()
    end=parse_time(params['to']) if 'to' in params else now
    start=parse_time(params['from']) if 'from' in params else end-timedelta(days=30)
    if not start<end or end-start>timedelta(days=MAX_DAYS) or end>now+timedelta(seconds=5): raise InvalidQuery('Invalid date range.')
    return kind,status,start,end,number(params.get('limit','20'),1,MAX_LIMIT),number(params.get('offset','0'),0,MAX_OFFSET)


def filtered(kind,owner,status,start,end):
    q=owner_query(kind,owner).filter(created_at__gte=start,created_at__lt=end)
    if status is not None:
        mapping=REGISTRY[kind].status_pairs
        q=q.exclude(status__in=[raw for raw,_ in mapping]) if status=='unknown' else q.filter(status__in=[raw for raw,norm in mapping if norm==status])
    return q


def iso(value): return value.isoformat() if value is not None else None


def duration(start,end):
    if start is None or end is None or timezone.is_naive(start) or timezone.is_naive(end) or end<start: return None
    return round((end-start).total_seconds()*1000,3)


def projection(kind,row,now):
    state=normalize(kind,row['status']); created=row['created_at']; started=row.get('started_at')
    finished=row.get('finished_at')
    if kind=='approval':
        finished=row.get('consumed_at') if row['status']=='consumed' else row.get('decided_at') if row['status'] in ('rejected','cancelled') else None
    # An approval decision is not consumption; an expiry deadline is not an actual terminal timestamp.
    if state not in TERMINAL: finished=None
    code=SAFE_ERRORS.get(row.get('error_code'))
    if code is None and state=='failed': code='execution_failed'
    if code is None and state=='interrupted': code='interrupted'
    name = None
    if kind == 'workflow' and isinstance(row.get('activity_name'), str):
        clean = ''.join(c for c in row['activity_name'][:100] if c.isprintable()).strip()
        version = row.get('activity_version')
        if clean and type(version) is int and version > 0:
            name = f'{clean} · v{version}'
    return dict(kind=kind,id=str(row['pk']),name=name,status=state,created_at=iso(created),started_at=iso(started),
                updated_at=iso(row.get('updated_at')),finished_at=iso(finished),
                elapsed_ms=duration(created,finished),execution_ms=duration(started,finished),queue_ms=duration(created,started),
                age_ms=duration(created,now) if state in ACTIVE else None,
                cancel_requested=row.get('cancel_requested'),failure_category=code,
                progress_percent=row.get('percent') if kind=='generation' and type(row.get('percent')) is int and 0<=row['percent']<=100 else None,
                cursor=row.get('cursor') if kind in ('workflow','quality') else None,
                approval_deadline_passed=(row['expires_at']<=now) if kind=='approval' and state in ACTIVE else None)


def summary(owner,params):
    kind,status,start,end,_,_=filters(params)
    rows=[]
    for k in ([kind] if kind else REGISTRY):
        counts=dict.fromkeys(STATES,0)
        for row in filtered(k,owner,status,start,end).order_by().values('status').annotate(count=Count('pk')):
            counts[normalize(k,row['status'])]+=row['count']
        rows.append(dict(kind=k,total=sum(counts.values()),counts=counts))
    return dict(schema=SCHEMA,from_at=iso(start),to_at=iso(end),total=sum(r['total'] for r in rows),subsystems=rows)


def activities(owner,params):
    now=timezone.now(); kind,status,start,end,limit,offset=filters(params,True,now)
    rows=[]
    for k in ([kind] if kind else REGISTRY):
        q=filtered(k,owner,status,start,end).order_by('-created_at','-pk').values(*REGISTRY[k].fields)
        rows.extend((k,r) for r in q[:offset+limit+1])
    # Stable total ordering; native UUID and numeric PK ordering retained within each kind.
    rows.sort(key=lambda item:(item[1]['created_at'],item[0],item[1]['pk']),reverse=True)
    page=rows[offset:offset+limit]; more=len(rows)>offset+limit
    next_offset=offset+limit if more and offset+limit<=MAX_OFFSET else None
    return dict(schema=SCHEMA,from_at=iso(start),to_at=iso(end),items=[projection(k,r,now) for k,r in page],
                next_offset=next_offset,window_exhausted=more and next_offset is None)


def identity(kind,value):
    if kind not in REGISTRY or type(value) is not str or len(value)>36: raise InvalidQuery('Invalid activity identity.')
    try:
        if kind in ('workflow','agent','quality','approval'):
            v=UUID(value)
            if str(v)!=value: raise ValueError()
            return v
        if not re.fullmatch(r'[1-9][0-9]{0,18}',value) or int(value)>2**63-1: raise ValueError()
        return int(value)
    except ValueError: raise InvalidQuery('Invalid activity identity.') from None


def lookup(kind,value,owner,extra=()):
    pk=identity(kind,value)
    return owner_query(kind,owner).filter(pk=pk).values(*REGISTRY[kind].fields,*extra).first()


def correlations(kind,row,owner):
    result=[]
    if kind=='approval':
        if owner_query('agent',owner).filter(pk=row['run_id']).exists(): result.append(dict(kind='agent',id=str(row['run_id'])))
    if kind in ('workflow','generation'):
        q=apps.get_model('enterprise_workflows.WorkflowArtifact').objects.filter(run__owner_sub=owner,job__owner_sub=owner)
        match=q.filter(**{('run_id' if kind=='workflow' else 'job_id'):row['pk']}).values('run_id','job_id').first()
        if match: result.append(dict(kind='generation' if kind=='workflow' else 'workflow',id=str(match['job_id' if kind=='workflow' else 'run_id'])))
    return result


def detail(kind,value,owner):
    row=lookup(kind,value,owner)
    if row is None: return None
    return dict(schema=SCHEMA,activity=projection(kind,row,timezone.now()),related=correlations(kind,row,owner))


def timeline(kind,value,owner):
    row=lookup(kind,value,owner,('events',) if kind=='workflow' else ())
    if row is None: return None
    events=[dict(event='created',at=iso(row['created_at']))]
    def append(event,at):
        if type(event) is str and event in SAFE_EVENTS and at is not None and not timezone.is_naive(at): events.append(dict(event=event,at=iso(at)))
    if kind=='workflow' and isinstance(row['events'],list):
        for event in row['events'][-32:]:
            if not isinstance(event,dict): continue
            try: at=parse_time(event.get('at'))
            except InvalidQuery: continue
            append(event.get('status'),at)
    if kind=='agent':
        from django.db.models.fields.json import KeyTextTransform
        q=apps.get_model('chat.AgentEvent').objects.filter(run_id=row['pk'],run__owner_sub=owner).annotate(safe_status=KeyTextTransform('status','payload')).order_by('-sequence').values('safe_status','created_at')[:32]
        for e in reversed(list(q)): append(e['safe_status'],e['created_at'])
    if kind=='generation': append('running',row.get('started_at'))
    if kind=='approval':
        if row.get('decided_at') and row['status'] in ('approved','consumed','rejected'): append('rejected' if row['status']=='rejected' else 'approved',row['decided_at'])
        append('consumed',row.get('consumed_at'))
    p=projection(kind,row,timezone.now())
    if row.get('finished_at') and p['status'] in TERMINAL: append(p['status'],row['finished_at'])
    # No claim of complete event history, and no fabricated timestamps.
    return dict(schema=SCHEMA,kind=kind,id=value,events=events,history_complete=False)


def diagnostics(owner,params):
    now=timezone.now(); kind,status,start,end,_,_=filters(params,False,now)
    result=[]
    for k in ([kind] if kind else REGISTRY):
        rows=filtered(k,owner,status,start,end).order_by('-created_at','-pk').values(*REGISTRY[k].fields)[:101]
        rows=list(rows); sample=[projection(k,r,now) for r in rows[:100]]
        elapsed=[r['elapsed_ms'] for r in sample if r['elapsed_ms'] is not None]
        result.append(dict(kind=k,sampled=len(sample),truncated=len(rows)>100,elapsed_samples=len(elapsed),mean_elapsed_ms=round(sum(elapsed)/len(elapsed),3) if elapsed else None,
                           cancellation_requested=sum(r['cancel_requested'] is True for r in sample),deadline_passed=sum(r['approval_deadline_passed'] is True for r in sample),
                           failure_categories={c:sum(r['failure_category']==c for r in sample) for c in sorted(set(SAFE_ERRORS.values())|{'execution_failed','interrupted'})}))
    return dict(schema=SCHEMA,from_at=iso(start),to_at=iso(end),subsystems=result,resource_attribution=False)
