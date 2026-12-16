"""Persistent identity binding for versioned enterprise workflows."""

from hmac import compare_digest

from .validation import digest
from .execution_contracts import (
    canonical_definition as definition,
    normalized_inputs,
    execution_selection,
    requires_approval,
    approval_target,
    operations,
)


BINDING_SCHEMA = 'enterprise-execution-binding-v1'

SUPPORTED_ENGINES = frozenset({
    'custom',
    'langchain',
    'llamaindex',
    'langgraph',
})


def require_supported_execution(value):

    selection = execution_selection(value)

    if selection['provider'] != 'ollama':
        raise ValueError('Local execution required.')

    if selection['engine'] not in SUPPORTED_ENGINES:
        raise ValueError('Enterprise framework unavailable.')

    from ai_frameworks.capabilities import require_capability

    require_capability(
        'enterprise_synthesis',
        selection['engine'],
        selection['provider'],
    )

    return selection


def evidence_digest(registry):

    if type(registry) is not list:
        raise ValueError('Invalid evidence registry.')

    records = []

    for number, row in enumerate(registry, 1):

        if type(row) is not dict:
            raise ValueError('Invalid evidence record.')

        if type(row.get('citation_id')) is not int or row['citation_id'] != number:
            raise ValueError('Invalid citation identity.')

        excerpts = row.get('excerpts')

        if (
            type(excerpts) is not list
            or not excerpts
            or any(type(part) is not str for part in excerpts)
        ):
            raise ValueError('Invalid evidence excerpts.')

        records.append({
            'citation_id': number,
            'excerpts': list(excerpts),
        })

    return digest(records)


def run_identity(run):

    spec = definition(run.definition)

    return {
        'run_id': str(run.pk),
        'owner_sub': run.owner_sub,
        'version_id': str(run.version_id),
        'definition': spec,
        'inputs': normalized_inputs(spec, run.inputs),
        'selection': require_supported_execution(spec),
        'references': run.evidence,
    }


def create_binding(run, registry):

    identity = run_identity(run)

    return {
        'schema': BINDING_SCHEMA,
        'identity_digest': digest(identity),
        'evidence_digest': evidence_digest(registry),
    }


def verify_binding(run, registry, binding):

    if type(binding) is not dict:
        raise ValueError('Invalid execution binding.')

    expected = create_binding(run, registry)

    if set(binding) != set(expected):
        raise ValueError('Invalid execution binding fields.')

    for key, value in expected.items():

        actual = binding.get(key)

        if type(actual) is not str:
            raise ValueError('Invalid execution binding value.')

        if not compare_digest(actual, value):
            raise ValueError('Execution binding mismatch.')

    return True


def create_approval_binding(run, registry, approval):

    binding = create_binding(run, registry)

    if (
        type(approval) is not dict
        or type(approval.get('id')) is not str
        or type(approval.get('digest')) is not str
    ):
        raise ValueError('Invalid approval identity.')

    result = {
        'approval_id': approval['id'],
        'approval_digest': approval['digest'],
        'execution': binding,
    }

    if definition(run.definition)['schema'] in (3, 4, 5):

        result.update(
            schema={3:'enterprise-approval-binding-v2',4:'enterprise-approval-binding-v3',5:'enterprise-approval-binding-v4'}[definition(run.definition)['schema']],
            runtime_digest=digest(run.execution_binding),
            target=approval_target(run.definition, run.cursor),
        )

    if definition(run.definition)['schema'] in (4, 5):
        result['expires_at'] = approval['expires_at']
    result['binding_digest'] = digest(result)

    return result


def verify_approval_binding(run, registry, binding):

    required = {
        'approval_id',
        'approval_digest',
        'execution',
        'binding_digest',
    }

    configurable = definition(run.definition)['schema'] in (3, 4, 5)

    if configurable:
        required.update({'schema', 'runtime_digest', 'target'})

    if definition(run.definition)['schema'] in (4, 5):
        required.add('expires_at')
    if type(binding) is not dict or set(binding) != required:
        raise ValueError('Missing persistent approval binding.')

    if any(
        type(binding[key]) is not str
        for key in (
            'approval_id',
            'approval_digest',
            'binding_digest',
        )
    ):
        raise ValueError('Invalid approval binding.')

    if configurable:

        if binding['schema'] != {3:'enterprise-approval-binding-v2',4:'enterprise-approval-binding-v3',5:'enterprise-approval-binding-v4'}[definition(run.definition)['schema']]:
            raise ValueError('Invalid approval binding version.')

        if type(binding['runtime_digest']) is not str:
            raise ValueError('Invalid approval runtime binding.')

        if not compare_digest(
            binding['runtime_digest'],
            digest(run.execution_binding),
        ):
            raise ValueError('Approved runtime configuration changed.')

        position = operations(run.definition).index('approve')

        if binding['target'] != approval_target(
            run.definition, position
        ):
            raise ValueError('Approved synthesis target changed.')

    if definition(run.definition)['schema'] in (4, 5):
        from django.utils.dateparse import parse_datetime
        from django.utils import timezone
        expiry = parse_datetime(binding['expires_at']) if type(binding['expires_at']) is str else None
        if expiry is None or timezone.is_naive(expiry):
            raise ValueError('Invalid tool approval expiry.')
    payload = {
        key: value
        for key, value in binding.items()
        if key != 'binding_digest'
    }

    if not compare_digest(
        binding['binding_digest'],
        digest(payload),
    ):
        raise ValueError('Approval binding changed.')

    return verify_binding(
        run,
        registry,
        binding['execution'],
    )

def create_runtime_binding(run, registry):

    from .synthesis import configuration

    selection = require_supported_execution(run.definition)

    config = configuration(selection['engine'])

    return {
        'evidence': create_binding(run, registry),
        'configuration_digest': digest(config),
        'generation_model': config['generation_model'],
    }


def verify_runtime_binding(run, registry, binding):

    if (
        type(binding) is not dict
        or set(binding) != {
            'evidence',
            'configuration_digest',
            'generation_model',
        }
    ):
        raise ValueError('Missing runtime binding.')

    verify_binding(
        run,
        registry,
        binding['evidence'],
    )

    expected = create_runtime_binding(run, registry)

    if (
        type(binding['generation_model']) is not str
        or binding['generation_model'] != expected['generation_model']
    ):
        raise ValueError('Execution model changed.')

    actual = binding['configuration_digest']

    if (
        type(actual) is not str
        or not compare_digest(
            actual,
            expected['configuration_digest'],
        )
    ):
        raise ValueError('Execution configuration changed.')

    return True


def verify_execution_deadline(run):
    """Expiry gates new schema 4/5 operations, not historical reads."""
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime

    if definition(run.definition)['schema'] in (4, 5):
        raw = run.approval_binding.get('expires_at')
        expiry = parse_datetime(raw) if type(raw) is str else None
        if expiry is None or timezone.is_naive(expiry) or expiry <= timezone.now():
            raise ValueError('Workflow approval expired.')


def verify_bound_run(run, registry):

    spec = definition(run.definition)

    if spec['schema'] == 1:
        return True

    verify_runtime_binding(
        run,
        registry,
        run.execution_binding,
    )

    if requires_approval(spec):

        verify_approval_binding(
            run,
            registry,
            run.approval_binding,
        )

    return True
