"""Short-lived transactional locks for enterprise result publication."""

from django.db import connection

from knowledge.models import KnowledgeDocument, KnowledgeChunk

from .models import Workflow, WorkflowVersion


def require_transaction():

    if (
        connection.vendor != 'postgresql'
        or not connection.in_atomic_block
    ):
        raise ValueError(
            'Publication requires a PostgreSQL transaction.'
        )


def lock_workflow_identity(run):

    require_transaction()

    identity = WorkflowVersion.objects.values(
        'workflow_id'
    ).get(pk=run.version_id)

    workflow = Workflow.objects.select_for_update().get(
        pk=identity['workflow_id']
    )

    version = WorkflowVersion.objects.select_for_update().get(
        pk=run.version_id,
        workflow_id=workflow.pk,
    )

    if (
        workflow.owner_sub != run.owner_sub
        or not version.published
        or version.definition != run.definition
    ):
        raise ValueError('Workflow identity changed.')


def lock_evidence(owner, refs, document_ids):

    require_transaction()

    if type(refs) is not list or len(refs) > 8:
        raise ValueError('Invalid evidence references.')

    pairs = []

    for ref in refs:

        if type(ref) is not dict:
            raise ValueError('Invalid evidence reference.')

        document_id = ref.get('document_id')
        chunk_index = ref.get('chunk_index')

        if (
            type(document_id) is not int
            or document_id < 1
            or type(chunk_index) is not int
            or chunk_index < 0
        ):
            raise ValueError('Invalid evidence identity.')

        pairs.append((document_id, chunk_index))

    if len(set(pairs)) != len(pairs):
        raise ValueError('Duplicate evidence reference.')

    ids = {pair[0] for pair in pairs}

    if document_ids is not None:

        if not ids.issubset(set(document_ids)):
            raise ValueError('Evidence outside document scope.')

        ids.update(document_ids)

    documents = list(
        KnowledgeDocument.objects
        .select_for_update()
        .filter(pk__in=ids, owner_sub=owner)
        .order_by('pk')
    )

    if {doc.pk for doc in documents} != ids:
        raise ValueError('Document access changed.')

    for document_id, chunk_index in sorted(pairs):

        KnowledgeChunk.objects.select_for_update().get(
            document_id=document_id,
            index=chunk_index,
        )
