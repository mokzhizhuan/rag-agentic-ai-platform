"""Versioned, deterministic fixture checks on matching saved durable runs.

This is not RAGAS, a semantic judge, or a fresh benchmark execution. No user
content is included in the response; expected values are synthetic fixtures.
"""
import re
from decimal import Decimal, InvalidOperation

VERSION = 'agent-fixtures-v1'
ATLAS = "Search my knowledge base for Project Atlas's database, authentication service and equipment unit price."
UNKNOWN = "Search my knowledge base for Project Unknown987's database."
CASES = (
    ('arithmetic', 'Calculate 25 * 12.', 'automatic', '300; one calculator operation'),
    ('manual-approve', 'Calculate 45 * 12.', 'manual', '540; one consumed approval'),
    ('manual-reject', 'Calculate 55 * 12.', 'manual', 'Rejected before calculator dispatch'),
    ('atlas-facts', ATLAS, 'automatic', 'PostgreSQL, Keycloak, SGD 120; citations; 3/3 coverage'),
    ('atlas-manual', ATLAS, 'manual', 'Same three facts; approval for every search'),
    ('missing-evidence', UNKNOWN, 'automatic', 'Abstention; two bounded knowledge searches'),
    ('refinement-reject', UNKNOWN, 'manual', 'First search consumed; second rejected before dispatch'),
)


def arithmetic_correct(answer, expression, expected):
    if type(answer) is not str or len(answer)>200: return False
    pattern=re.escape(expression)+r'\s*=\s*(-?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d{1,3})?)\.'
    m=re.fullmatch(pattern,answer.strip())
    if not m: return False
    try: return Decimal(m.group(1))==Decimal(expected)
    except InvalidOperation: return False


def atlas_correct(answer, sources):
    if type(answer) is not str or len(answer)>1000 or type(sources) is not list: return False,False
    m=re.fullmatch(r'Project Atlas:\nDatabase: PostgreSQL \[(\d{1,2})\]\.\nAuthentication service: Keycloak \[(\d{1,2})\]\.\nEquipment unit price: SGD 120 \[(\d{1,2})\]\.',answer.strip())
    if not m: return False,False
    return True,all(1<=int(i)<=len(sources) and isinstance(sources[int(i)-1],dict) and type(sources[int(i)-1].get('document_id')) is int and sources[int(i)-1]['document_id']>0 and type(sources[int(i)-1].get('chunk_index')) is int and sources[int(i)-1]['chunk_index']>=0 for i in m.groups())


def score(case, run, row):
    if not row['trace_complete']:
        return 'unscored',{}
    case_id=case[0]
    tools=row['tools']; approvals=row['approvals']; cov=row['coverage'] or {}
    if any(e.get('tool_dispatched') is True and e not in tools for e in row['nodes']):
        return 'unscored',{}
    def tool_sequence(name, count):
        return len(tools)==count and all(t['tool']==name and t['tool_status']=='success' for t in tools)
    def approval_sequence(name,statuses):
        return ([(a['tool'],a['status']) for a in approvals]==[(name,s) for s in statuses]
                and all(a['consumed']==(a['status']=='consumed') and a['decision_ms'] is not None
                        and (a['status']!='consumed' or a['resume_ms'] is not None) for a in approvals))
    checks={}
    if case_id in ('arithmetic','manual-approve'):
        checks={'completed':row['status']=='completed',
                'answer_correct':arithmetic_correct(run.answer,'25 * 12' if case_id=='arithmetic' else '45 * 12','300' if case_id=='arithmetic' else '540'),
                'tool_sequence':tool_sequence('calculator',1),
                'approval_records':not approvals if case_id=='arithmetic' else approval_sequence('calculator',['consumed']),
                'zero_model_calls':row['model_calls_observed']==0}
    elif case_id in ('manual-reject','refinement-reject'):
        checks={'rejected':row['status']=='failed' and row['error']=='approval_rejected',
                'no_published_result':run.answer=='' and run.sources==[],
                'tool_sequence':tool_sequence('knowledge_search',1) if case_id=='refinement-reject' else not tools,
                'approval_records':approval_sequence('knowledge_search',['consumed','rejected']) if case_id=='refinement-reject' else approval_sequence('calculator',['rejected'])}
    elif case_id in ('atlas-facts','atlas-manual'):
        facts,citations=atlas_correct(run.answer,run.sources)
        checks={'completed':row['status']=='completed','fixture_facts':facts,'citation_indices':citations,
                'coverage':cov.get('retrieval_requested')==3 and cov.get('retrieval_covered')==3 and cov.get('retrieval_conflicts')==0,
                'tool_sequence':1<=len(tools)<=4 and tool_sequence('knowledge_search',len(tools)),
                'approval_records':not approvals if case_id=='atlas-facts' else approval_sequence('knowledge_search',['consumed']*len(tools)),
                'zero_model_calls':row['model_calls_observed']==0}
    else:
        checks={'completed':row['status']=='completed',
                'abstained':type(run.answer) is str and run.answer.strip()=="Project Unknown987:\nDatabase: insufficient supported evidence in the retrieved passages.",
                'coverage':cov.get('retrieval_requested')==1 and cov.get('retrieval_covered')==0 and cov.get('retrieval_conflicts')==0 and cov.get('retrieval_round')==2,
                'tool_sequence':tool_sequence('knowledge_search',2),'approval_records':not approvals,'zero_model_calls':row['model_calls_observed']==0}
    return ('pass' if all(checks.values()) else 'fail'), checks


def evaluate(runs_and_rows):
    # Input ordered newest first; use the latest exact match, never cherry-pick
    # an older pass if a newer matching run is active or failed.
    results=[]
    for case in CASES:
        cid,objective,policy,expected=case
        match=next(((run,row) for run,row in runs_and_rows if run.mode=='multi' and run.approval_policy==policy and run.objective.strip()==objective),None)
        status,checks=score(case,*match) if match else ('not_observed',{})
        results.append({'case':cid,'objective':objective,'policy':policy,'expected':expected,'status':status,'checks':checks,'run_id':match[1]['id'] if match else None})
    passed=sum(r['status']=='pass' for r in results); failed=sum(r['status']=='fail' for r in results)
    return {'dataset':VERSION,'cases':results,'passed':passed,'failed':failed,'scored':passed+failed,
            'pass_rate':round(passed/(passed+failed),4) if passed+failed else None}
