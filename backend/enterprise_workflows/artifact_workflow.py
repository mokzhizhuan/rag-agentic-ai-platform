"""Schema 5: a bounded schema 4 workflow followed by one approved export."""
from copy import deepcopy
from types import SimpleNamespace, MappingProxyType
from .configurable import STEP_ID, MAX_STEPS, compile_definition
from . import tool_workflow, runtime_contracts

FORMATS = MappingProxyType({
    'text': ('txt', 'text/plain; charset=utf-8'),
    'json': ('json', 'application/json'),
    'markdown': ('md', 'text/markdown; charset=utf-8'),
    'pdf': ('pdf', 'application/pdf'),
    'csv': ('csv', 'text/csv; charset=utf-8'),
    'word': ('docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
    'excel': ('xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
    'powerpoint': ('pptx', 'application/vnd.openxmlformats-officedocument.presentationml.presentation'),
})
POLICY = 'enterprise-grounded-export-v1'
MAX_BYTES = 1024 * 1024
MAX_SOURCE_BYTES = 48 * 1024


def compile_definition_five(value):
    if (type(value) is not dict or set(value) != {'schema', 'steps'}
            or type(value['schema']) is not int or value['schema'] != 5):
        raise ValueError('Invalid artifact workflow.')
    rows = value['steps']
    if type(rows) is not list or not 4 <= len(rows) <= MAX_STEPS or any(type(row) is not dict for row in rows):
        raise ValueError('Invalid artifact workflow steps.')
    export = rows[-1]
    if set(export) != {'id', 'type', 'format', 'inputs'} or export['type'] != 'artifact':
        raise ValueError('A final artifact operation is required.')
    if any(row.get('type')=='tool' for row in rows[:-1]):
        base = tool_workflow.compile_definition_four({'schema': 4, 'steps': rows[:-1]})
    else:
        base = compile_definition({'schema':3,'steps':rows[:-1]}).as_definition()
        if [row['type'] for row in base['steps']] not in (['retrieve','approve','synthesize'], ['retrieve','approve','synthesize','evaluate']):
            raise ValueError('Mandatory approval required for export.')
    ident = export['id']
    if (type(ident) is not str or not STEP_ID.fullmatch(ident) or ident == 'workflow'
            or ident in {row['id'] for row in base['steps']}):
        raise ValueError('Invalid artifact step identity.')
    if type(export['format']) is not str or export['format'] not in FORMATS:
        raise ValueError('Unsupported artifact format.')
    synth = next(s for s in base['steps'] if s['type'] == 'synthesize')
    expected = {'answer': synth['id']+'.answer', 'approval': base['steps'][1]['id']+'.approval'}
    if export['inputs'] != expected:
        raise ValueError('Invalid artifact references.')
    return {'schema': 5, 'steps': [*base['steps'], deepcopy(export)]}


def projection(value):
    rows = compile_definition_five(value)['steps'][:-1]
    return {'schema': 4 if any(row['type']=='tool' for row in rows) else 3, 'steps': rows}


def approval_target(value):
    spec = compile_definition_five(value)
    base = projection(spec)
    target = tool_workflow.approval_target(base) if base['schema']==4 else {
        'schema':3,'policy':POLICY,'approval_step_id':base['steps'][1]['id'],'tools':[],
        'synthesis':next(s for s in base['steps'] if s['type']=='synthesize')}
    return {'schema':5,'policy':POLICY,'workflow':target,'artifact':deepcopy(spec['steps'][-1])}


def projected_run(run):
    spec = compile_definition_five(run.definition)
    n = len(spec['steps'])
    if type(run.cursor) is not int or not 0 <= run.cursor <= n:
        raise ValueError('Invalid artifact cursor.')
    if run.status not in ('queued', 'running', 'awaiting_approval', 'completed') or run.cancel_requested is not False:
        raise ValueError('Invalid artifact workflow state.')
    if (run.status == 'completed') != (run.cursor == n):
        raise ValueError('Invalid artifact terminal cursor.')
    if run.cursor >= n-1 and run.status == 'awaiting_approval':
        raise ValueError('Invalid artifact approval position.')
    fields = ('inputs','cancel_requested','execution_binding','approval_binding','approval','provenance','evaluation','answer','evidence','tool_results')
    base = projection(spec)
    if base['schema']==3 and run.tool_results != []:
        raise ValueError('Unexpected tool results.')
    return SimpleNamespace(**{k:getattr(run,k) for k in fields}, definition=base,
                           cursor=min(run.cursor,n-1), status='completed' if run.cursor>=n-1 else run.status)


def validate_state(run):
    projected = projected_run(run)
    return (tool_workflow if projected.definition['schema']==4 else runtime_contracts).validate_state(projected)


def resolve_step(run):
    validate_state(run)
    if run.status != 'running':
        raise ValueError('Artifact workflow not running.')
    row = compile_definition_five(run.definition)['steps'][run.cursor]
    if row['type'] == 'artifact':
        return SimpleNamespace(id=row['id'], operation='artifact'), {'step': row}
    projected = projected_run(run)
    return (tool_workflow if projected.definition['schema']==4 else runtime_contracts).resolve_step(projected)


def catalog():
    return {'schema': 5, 'policy': POLICY, 'runtime_verified': False, 'max_jobs': 1,
            'additional_model_calls': 0, 'approval_required': True, 'max_bytes': MAX_BYTES,
            'formats': [{'id': name, 'extension': ext} for name, (ext, _) in FORMATS.items()]}
