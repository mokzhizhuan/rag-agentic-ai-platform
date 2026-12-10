"""Schema 4: one approval authorizes a bounded, static read-only tool sequence.
Tool results are separately published, never promoted to document citations.
"""
from copy import deepcopy
from types import SimpleNamespace
from .configurable import compile_definition, STEP_ID, MAX_STEPS
from .governed_tools import validate_call, MAX_TOOLS, POLICY
from . import runtime_contracts


def compile_definition_four(value):
    if type(value) is not dict or set(value) != {'schema','steps'} or type(value['schema']) is not int or value['schema'] != 4:
        raise ValueError('Invalid tool workflow.')
    rows = value['steps']
    if type(rows) is not list or not 4 <= len(rows) <= MAX_STEPS or any(type(s) is not dict for s in rows):
        raise ValueError('Invalid tool workflow steps.')
    ops = [s.get('type') for s in rows]
    tools = [s for s in rows if s.get('type')=='tool']
    if not 1 <= len(tools) <= MAX_TOOLS or ops not in (['retrieve','approve']+['tool']*len(tools)+['synthesize'], ['retrieve','approve']+['tool']*len(tools)+['synthesize','evaluate']):
        raise ValueError('Unsupported tool sequence.')
    projected = compile_definition({'schema':3,'steps':[s for s in rows if s['type']!='tool']}).as_definition()
    ordinary = iter(projected['steps'])
    ids = set(); result=[]
    for row in rows:
        ident = row.get('id')
        if type(ident) is not str or STEP_ID.fullmatch(ident) is None or ident=='workflow' or ident in ids:
            raise ValueError('Invalid step identity.')
        ids.add(ident)
        if row['type']=='tool':
            if set(row) != {'id','type','tool','transport','arguments','inputs'}:
                raise ValueError('Invalid tool fields.')
            expected={'approval':rows[1]['id']+'.approval'}
            if row['tool'] in ('knowledge_search','document_metadata'):
                expected['document_ids']='workflow.document_ids'
            if row['tool']=='knowledge_search':
                expected['question']='workflow.question'
            if row['inputs'] != expected:
                raise ValueError('Invalid tool dependencies.')
            result.append({**deepcopy(row),'arguments':validate_call(row['tool'],row['transport'],row['arguments'])})
        else:
            result.append(next(ordinary))
    return {'schema':4,'steps':result}


def tool_steps(value):
    return [s for s in compile_definition_four(value)['steps'] if s['type']=='tool']


def projection(value):
    return {'schema':3,'steps':[s for s in compile_definition_four(value)['steps'] if s['type']!='tool']}


def projected_run(run):
    value=compile_definition_four(run.definition)
    cursor=run.cursor
    if type(cursor) is not int or not 0 <= cursor <= len(value['steps']):
        raise ValueError('Invalid tool cursor.')
    if (run.status=='completed') != (cursor==len(value['steps'])):
        raise ValueError('Invalid tool terminal cursor.')
    completed=[s for s in value['steps'][:cursor] if s['type']=='tool']
    if type(run.tool_results) is not list or len(run.tool_results)!=len(completed):
        raise ValueError('Invalid tool state.')
    for step,row in zip(completed,run.tool_results):
        if type(row) is not dict or row.get('step_id')!=step['id']:
            raise ValueError('Invalid tool step output.')
    fields=('inputs','status','cancel_requested','execution_binding','approval_binding','approval','provenance','evaluation','answer','evidence')
    return SimpleNamespace(**{k:getattr(run,k) for k in fields},definition=projection(value),cursor=cursor-len(completed))


def validate_state(run):
    return runtime_contracts.validate_state(projected_run(run))


def resolve_step(run):
    projected=projected_run(run)
    runtime_contracts.validate_state(projected)
    if run.status!='running':
        raise ValueError('Tool workflow not running.')
    row=compile_definition_four(run.definition)['steps'][run.cursor]
    if row['type']=='tool':
        return SimpleNamespace(id=row['id'],operation='tool'), {'step':row}
    return runtime_contracts.resolve_step(projected)


def approval_target(value):
    spec=compile_definition_four(value)
    return {'schema':4,'policy':POLICY,'approval_step_id':spec['steps'][1]['id'],
            'tools':tool_steps(spec),'synthesis':next(s for s in spec['steps'] if s['type']=='synthesize')}
