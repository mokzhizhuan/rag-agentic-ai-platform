"""Local, bounded, allowlisted projections of durable agent history.

No arbitrary strings, arguments, answers, owner IDs, or passage contents are
copied to telemetry. Counts describe recorded events, not unobserved work.
"""
from collections import Counter
from math import isfinite
from .privacy import ALLOWED_NODES
from ai_frameworks.langgraph_agent.performance import TIMINGS as PERFORMANCE_TIMINGS

LIMIT = 50
EVENT_LIMIT = 100
APPROVAL_LIMIT = 10
TERMINAL = {'completed', 'failed', 'cancelled', 'interrupted'}
RUN_STATUSES = TERMINAL | {'queued', 'running', 'awaiting_approval'}
APPROVAL_STATUSES = {'pending', 'approved', 'consumed', 'rejected', 'expired', 'cancelled'}
EVENT_STATUSES = RUN_STATUSES | {'security_denied'} | {'approval_'+s for s in APPROVAL_STATUSES}
NODES = frozenset(n for n in ALLOWED_NODES if n.startswith(('advanced_', 'multi_')))
TOOLS = {'calculator', 'knowledge_search'}
TOOL_NODES = {'advanced_tool', 'multi_knowledge', 'multi_calculation'}
ERRORS = {'approval_state_changed', 'approval_evidence_changed', 'retrieval_evidence_changed',
          'invalid_state', 'approval_expired', 'approval_rejected', 'uncertain_execution',
          'execution_error', 'provider_error', 'tool_error', 'iteration_limit', 'tool_limit',
          'model_limit', 'invalid_decision', 'invalid_output', 'budget_limit', 'verification_failed',
          'verification_missing_task', 'verification_result_mismatch', 'verification_missing_evidence',
          'verification_ambiguous_price', 'verification_invalid_citation', 'verification_missing_citation',
          'verification_model_rejected', 'verification_invalid_verdict', 'routing_disallowed'}


def enum(value, allowed, default=None):
    return value if type(value) is str and value in allowed else default


def number(value, maximum, integer=False):
    if type(value) is int or (not integer and type(value) is float):
        if 0 <= value <= maximum and isfinite(value):
            return value if integer else round(value, 2)
    return None


def duration(start, end):
    if start is None or end is None:
        return None
    return number((end-start).total_seconds()*1000, 1e12)


def stats(values):
    values = [v for v in values if v is not None]
    return {'samples':len(values), 'average_ms':round(sum(values)/len(values), 2) if values else None}


def safe_event(event):
    p = event.payload if type(event.payload) is dict else {}
    result = {'sequence':event.sequence}
    for k, allowed in (('node',NODES), ('status',EVENT_STATUSES), ('tool',TOOLS),
                       ('tool_status',{'success','error'}), ('tool_transport',{'mcp','native'}),
                       ('error_code',ERRORS)):
        v=enum(p.get(k),allowed)
        if v is not None: result[k]=v
    for k, cap in (('model_call_count',10),('tool_call_count',5),('task_count',4),('iteration_count',5)):
        v=number(p.get(k),cap,True)
        if v is not None: result[k]=v
    if result.get('node') in NODES:
        v=number(p.get('node_duration_ms'),1e12)
        if v is not None: result['node_duration_ms']=v
    if result.get('status')=='approval_pending':
        v=number(p.get('preparation_ms'),1e12)
        if v is not None: result['preparation_ms']=v
    if result.get('node') in TOOL_NODES and type(p.get('tool_dispatched')) is bool:
        result['tool_dispatched']=p['tool_dispatched']
        if p['tool_dispatched']:
            v=number(p.get('tool_dispatch_ms'),1e12)
            if v is not None: result['tool_dispatch_ms']=v
            from ai_frameworks.langgraph_agent.performance import safe_profile
            result.update(safe_profile(p))
    if result.get('node')=='multi_knowledge':
        r,c,f,n=(number(p.get(k),cap,True) for k,cap in (('retrieval_requested',3),('retrieval_covered',3),('retrieval_conflicts',3),('retrieval_round',2)))
        if r and n and c is not None and f is not None and c+f<=r:
            result.update(retrieval_requested=r,retrieval_covered=c,retrieval_conflicts=f,retrieval_round=n)
    return result


def project_run(run, events, approvals):
    truncated = len(events)>EVENT_LIMIT or len(approvals)>APPROVAL_LIMIT
    trace = [safe_event(e) for e in events[:EVENT_LIMIT]]
    terminal=enum(run.status,TERMINAL)
    complete=bool(terminal and duration(run.created_at,run.finished_at) is not None and not truncated and trace and trace[-1].get('status')==terminal
                  and 'node' not in trace[-1] and [e['sequence'] for e in trace]==list(range(1,len(trace)+1)))
    nodes=[e for e in trace if e.get('node') in NODES]
    # Legacy events may represent reservations or cancellation. Never infer a
    # measured dispatch from those; label them as recorded legacy outcomes.
    tools=[e for e in nodes if e.get('node') in TOOL_NODES and e.get('tool') in TOOLS and e.get('tool_status') in ('success','error') and e.get('tool_dispatched') is not False]
    approval_rows=[]
    for a in approvals[:APPROVAL_LIMIT]:
        status=enum(a.status,APPROVAL_STATUSES,'unknown')
        approval_rows.append({'tool':enum(a.tool,TOOLS,'unknown'),'status':status,
                              'consumed':a.consumed_at is not None,
                              'decision_ms':duration(a.created_at,a.decided_at) if status in ('approved','consumed','rejected') else None,
                              'resume_ms':duration(a.decided_at,a.consumed_at) if status=='consumed' else None})
    coverage=next((e for e in reversed(nodes) if 'retrieval_requested' in e and e.get('tool_status')=='success' and e.get('tool_dispatched') is not False),None)
    counters=[e['model_call_count'] for e in trace if 'model_call_count' in e]
    return {'id':str(run.pk),'mode':enum(run.mode,{'single','multi'},'unknown'),
            'policy':enum(run.approval_policy,{'automatic','manual'},'unknown'),
            'status':enum(run.status,RUN_STATUSES,'unknown'),
            'error':enum(run.error_code,ERRORS,'unknown') if run.error_code else None,
            'created_at':run.created_at.isoformat(),'wall_ms':duration(run.created_at,run.finished_at) if terminal else None,
            'trace_complete':complete,'truncated':truncated,
            'events':trace,'nodes':nodes,'tools':tools,'approvals':approval_rows,
            'model_calls_observed':max(counters) if counters else None,
            'coverage':{k:coverage[k] for k in ('retrieval_requested','retrieval_covered','retrieval_conflicts','retrieval_round')} if coverage else None,
            'security_denials':sum(e.get('status')=='security_denied' for e in trace),
            'preparation_ms': [e['preparation_ms'] for e in trace if e.get('status')=='approval_pending' and 'preparation_ms' in e]}


def summarize(rows):
    statuses=Counter(r['status'] for r in rows)
    terminal=sum(statuses[s] for s in TERMINAL)
    nodes=[e for r in rows for e in r['nodes']]
    tools=[e for r in rows for e in r['tools']]
    approvals=[a for r in rows for a in r['approvals']]
    cov=[r['coverage'] for r in rows if r['status']=='completed' and r['trace_complete'] and r['coverage'] is not None]
    requested=sum(c['retrieval_requested'] for c in cov)
    covered=sum(c['retrieval_covered'] for c in cov)
    return {'runs':len(rows),'statuses':dict(statuses),'terminal_runs':terminal,
            'completion_rate':round(statuses['completed']/terminal,4) if terminal else None,
            'failure_codes':dict(Counter(r['error'] for r in rows if r['error'] is not None)),
            'observed_model_calls':sum(r['model_calls_observed'] for r in rows if r['model_calls_observed'] is not None),
            'model_count_samples':sum(r['model_calls_observed'] is not None for r in rows),
            'wall_time':stats(r['wall_ms'] for r in rows),
            'node_metrics':[{'node':name,'visits':sum(e['node']==name for e in nodes),
                             **stats(e.get('node_duration_ms') for e in nodes if e['node']==name)} for name in sorted({e['node'] for e in nodes})],
            'tool_metrics':[{'tool':name,'recorded_outcomes':sum(e['tool']==name for e in tools),
                             'successes':sum(e['tool']==name and e['tool_status']=='success' for e in tools),
                             'legacy_outcomes':sum(e['tool']==name and 'tool_dispatched' not in e for e in tools),
                             **stats(e.get('tool_dispatch_ms') for e in tools if e['tool']==name and e.get('tool_dispatched') is True)} for name in sorted({e['tool'] for e in tools})],
            'embedding_cache':dict(Counter(e['embedding_cache'] for e in tools if 'embedding_cache' in e)),
            'performance_stages':{k:stats(e.get(k) for e in tools) for k in sorted({k for e in tools for k in e if k in PERFORMANCE_TIMINGS})},
            'approval_statuses':dict(Counter(a['status'] for a in approvals)),
            'decision_time':stats(a['decision_ms'] for a in approvals),'resume_time':stats(a['resume_ms'] for a in approvals),
            'preparation_time':stats(v for r in rows for v in r['preparation_ms']),
            'retrieval':{'runs':len(cov),'covered':covered,'requested':requested,
                         'conflicts':sum(c['retrieval_conflicts'] for c in cov),
                         'refined_runs':sum(c['retrieval_round']==2 for c in cov),
                         'coverage_rate':round(covered/requested,4) if requested else None},
            'security_denials':sum(r['security_denials'] for r in rows),
            'truncated_runs':sum(r['truncated'] for r in rows)}
