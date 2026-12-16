"""Owner-scoped conversation organization; existing chat contracts unchanged."""
from collections.abc import Mapping
import unicodedata
from django.db import IntegrityError, transaction
from django.db.models.functions import Substr
from core.quotas import limit_inflight
from .conversation_titles import suggest_title
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from .models import Conversation, ConversationFolder


def label(value, limit):
    if not isinstance(value, str) or any(unicodedata.category(c).startswith('C') for c in value):
        raise ValueError
    value = value.strip()
    if not 1 <= len(value) <= limit:
        raise ValueError
    return value


def folder_data(f):
    return {'id': f.pk, 'name': f.name}


def chat_data(c):
    return {'id': c.pk, 'title': c.title, 'folder_id': c.folder_id, 'pinned': c.pinned, 'archived': c.archived, 'updated_at': c.updated_at.isoformat()}


def private(data, status=200):
    response = Response(data, status=status)
    response['Cache-Control'] = 'no-store'
    return response


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def organization(request):
    owner = request.user.sub
    q = request.query_params.get('q', '')
    try:
        page = int(request.query_params.get('page', '1'))
        size = int(request.query_params.get('size', '20'))
        archived = request.query_params.get('archived', '0')
        if not 1 <= page <= 100000 or size not in (10, 20, 50) or archived not in ('0', '1') or len(q) > 160:
            raise ValueError
    except ValueError:
        return private({'detail': 'Invalid list parameters.'}, 400)
    items = Conversation.objects.filter(owner_sub=owner, archived=archived == '1')
    if q.strip():
        items = items.filter(title__icontains=q.strip())
    scope = request.query_params.get('folder', 'all')
    if scope == 'none':
        items = items.filter(folder__isnull=True)
    elif scope != 'all':
        if not scope.isdecimal() or len(scope) > 18:
            return private({'detail': 'Invalid folder.'}, 400)
        get_object_or_404(ConversationFolder, owner_sub=owner, pk=int(scope))
        items = items.filter(folder_id=int(scope))
    count = items.count()
    page = min(page, max(1, (count + size - 1) // size))
    rows = items.order_by('-pinned', '-updated_at', '-pk')[(page-1)*size:page*size]
    return private({'conversations': [chat_data(c) for c in rows], 'count': count, 'page': page,
                    'folders': [folder_data(f) for f in ConversationFolder.objects.filter(owner_sub=owner).order_by('name', 'pk')[:100]]})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def folders(request):
    try:
        if not isinstance(request.data, Mapping) or set(request.data) != {'name'}:
            raise ValueError
        name = label(request.data['name'], 80)
    except ValueError:
        return private({'detail': 'Invalid folder name.'}, 400)
    owner = request.user.sub
    try:
        with transaction.atomic():
            # Serialize folder creation per owner on the platform's PostgreSQL database.
            from django.db import connection
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 1805))', [owner])
            if ConversationFolder.objects.filter(owner_sub=owner).count() >= 100:
                return private({'detail': 'Folder limit reached.'}, 400)
            f = ConversationFolder.objects.create(owner_sub=owner, name=name)
    except IntegrityError:
        return private({'detail': 'Folder name already exists.'}, 409)
    return private(folder_data(f), 201)


@api_view(['PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
def folder_detail(request, pk):
    owner = request.user.sub
    try:
        with transaction.atomic():
            f = get_object_or_404(ConversationFolder.objects.select_for_update(), owner_sub=owner, pk=pk)
            if request.method == 'DELETE':
                # SET_NULL preserves conversation IDs and messages.
                f.delete()
                return private(None, 204)
            if not isinstance(request.data, Mapping) or set(request.data) != {'name'}:
                raise ValueError
            f.name = label(request.data['name'], 80)
            f.save(update_fields=['name'])
            return private(folder_data(f))
    except ValueError:
        return private({'detail': 'Invalid folder name.'}, 400)
    except IntegrityError:
        return private({'detail': 'Folder name already exists.'}, 409)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def update_conversation(request, pk):
    owner = request.user.sub
    data = request.data
    try:
        if not isinstance(data, Mapping) or not data or set(data) - {'title', 'folder_id', 'pinned', 'archived', 'expected_title'}:
            raise ValueError
        changes = dict(data)
        expected = changes.pop('expected_title', None)
        if 'expected_title' in data and ('title' not in changes or not isinstance(expected, str) or len(expected) > 160):
            raise ValueError
        if 'title' in changes:
            changes['title'] = label(changes['title'], 160)
        for key in ('pinned', 'archived'):
            if key in changes and type(changes[key]) is not bool:
                raise ValueError
        if 'folder_id' in changes and changes['folder_id'] is not None and (type(changes['folder_id']) is not int or not 0 < changes['folder_id'] < 2**63):
            raise ValueError
    except ValueError:
        return private({'detail': 'Invalid conversation update.'}, 400)
    with transaction.atomic():
        if changes.get('folder_id') is not None:
            get_object_or_404(ConversationFolder.objects.select_for_update(), owner_sub=owner, pk=changes['folder_id'])
        c = get_object_or_404(Conversation.objects.select_for_update(), owner_sub=owner, pk=pk)
        if expected is not None and c.title != expected:
            return private({'detail': 'Title changed. Reload before renaming.'}, 409)
        for key, value in changes.items():
            setattr(c, key, value)
        c.save(update_fields=list(changes))
        return private(chat_data(c))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@limit_inflight('chat', 'CHAT_ACTIVE', 'CHAT_GLOBAL_ACTIVE')
def title_suggestion(request, pk):
    data = request.data
    if not isinstance(data, Mapping) or set(data) != {'mode'} or data['mode'] not in ('topic', 'ollama'):
        return private({'detail': 'Invalid title request.'}, 400)
    conversation = get_object_or_404(Conversation, owner_sub=request.user.sub, pk=pk)
    # Bound the selected database value before it reaches Python.
    prompt = first_title_prompt(conversation)
    if not prompt:
        return private({'detail': 'No user message available.'}, 400)
    title, method = suggest_title(prompt, data['mode'], context=recent_title_prompts(conversation), current_title=conversation.title)
    return private({'title': title, 'method': method, 'expected_title': conversation.title, 'changed': method != 'unchanged'})


def first_title_prompt(conversation):
    return conversation.messages.filter(role='user').order_by('pk').annotate(
        title_input=Substr('content', 1, 1500)).values_list('title_input', flat=True).first()


def recent_title_prompts(conversation):
    # First user message is fetched separately; add up to five recent user turns.
    messages = conversation.messages.filter(role='user').order_by('pk')
    first = messages.values_list('pk', flat=True).first()
    if first is None:
        return []
    return list(reversed(list(messages.exclude(pk=first).order_by('-pk').annotate(
        title_input=Substr('content', 1, 800)).values_list('title_input', flat=True)[:5])))


def matching_title_ids(owner, scope):
    if not isinstance(scope, Mapping) or set(scope) != {'q', 'folder', 'archived'}:
        return private({'detail': 'Invalid title scope.'}, 400)
    q, folder, archived = scope['q'], scope['folder'], scope['archived']
    if not isinstance(q, str) or len(q) > 160 or not isinstance(folder, str) or type(archived) is not bool:
        return private({'detail': 'Invalid title scope.'}, 400)
    items = Conversation.objects.filter(owner_sub=owner, archived=archived)
    if q.strip():
        items = items.filter(title__icontains=q.strip())
    if folder == 'none':
        items = items.filter(folder__isnull=True)
    elif folder != 'all':
        if not folder.isdecimal() or len(folder) > 18:
            return private({'detail': 'Invalid folder.'}, 400)
        get_object_or_404(ConversationFolder, owner_sub=owner, pk=int(folder))
        items = items.filter(folder_id=int(folder))
    ids = list(items.order_by('pk').values_list('pk', flat=True)[:501])
    if len(ids) > 500:
        return private({'detail': 'More than 500 matches. Narrow your search or folder.'}, 400)
    return private({'ids': ids})


def valid_ids(ids):
    return (isinstance(ids, list) and 1 <= len(ids) <= 20 and
            all(type(pk) is int and 0 < pk < 2**63 for pk in ids) and len(set(ids)) == len(ids))


@api_view(['POST', 'PATCH'])
@permission_classes([IsAuthenticated])
def bulk_titles(request):
    """Bounded scope snapshot; legacy quick preview; atomic compare-and-set per apply batch."""
    owner = request.user.sub
    data = request.data
    if request.method == 'POST':
        if isinstance(data, Mapping) and set(data) == {'scope'}:
            return matching_title_ids(owner, data['scope'])
        if not isinstance(data, Mapping) or set(data) != {'ids'} or not valid_ids(data['ids']):
            return private({'detail': 'Select 1 to 20 conversations.'}, 400)
        ids = data['ids']
        items = Conversation.objects.filter(owner_sub=owner, pk__in=ids).in_bulk()
        if len(items) != len(ids):
            return private({'detail': 'Conversation not found.'}, 404)
        suggestions = []
        for pk in ids:
            c = items[pk]
            prompt = first_title_prompt(c)
            if prompt:
                title, method = suggest_title(prompt, 'topic', context=recent_title_prompts(c), current_title=c.title)
                if method != 'unchanged':
                    suggestions.append({'id': pk, 'title': title, 'expected_title': c.title, 'method': method})
        return private({'suggestions': suggestions, 'unchanged_or_empty': len(ids) - len(suggestions)})
    try:
        if not isinstance(data, Mapping) or set(data) != {'changes'} or not isinstance(data['changes'], list):
            raise ValueError
        changes = data['changes']
        if not 1 <= len(changes) <= 20 or any(not isinstance(c, Mapping) or set(c) != {'id', 'title', 'expected_title'} for c in changes):
            raise ValueError
        ids = [c['id'] for c in changes]
        if not valid_ids(ids):
            raise ValueError
        parsed = {}
        for c in changes:
            expected = c['expected_title']
            if not isinstance(expected, str) or len(expected) > 160:
                raise ValueError
            parsed[c['id']] = (label(c['title'], 160), expected)
    except ValueError:
        return private({'detail': 'Invalid title changes.'}, 400)
    with transaction.atomic():
        # Lock every selected conversation in a deterministic order before any write.
        items = list(Conversation.objects.filter(owner_sub=owner, pk__in=ids).order_by('pk').select_for_update())
        if len(items) != len(ids):
            return private({'detail': 'Conversation not found.'}, 404)
        if any(c.title != parsed[c.pk][1] for c in items):
            return private({'detail': 'A title changed. Refresh and preview again.'}, 409)
        for c in items:
            c.title = parsed[c.pk][0]
            c.save(update_fields=['title'])
        return private({'updated': len(items)})
