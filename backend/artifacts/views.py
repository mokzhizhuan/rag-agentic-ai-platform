from core.quotas import limit_inflight
import logging
import hashlib
import os
import re
import uuid
from collections.abc import Mapping
from django.core.files.base import ContentFile
from django.db import connection, transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from chat.models import Conversation
from .generator import (ArtifactGenerationError, create_artifact, FORMAT_EXT,
                        validate_provider_format)
from .models import GeneratedArtifact
from .references import ReferenceError
from .multimodal import prepare_references
from .generator import resolve_output_format
from .naming import FilenameError, generated_filename, validate_filename, capture_generated_title, available_filename
from .video_builder import build_video, VideoBuildError
from .models import CharacterProfile
from .characters import ROLE_PROMPTS, LOCK_PROMPT
from config.secret_manager import is_openai_configured
from config.text_providers import HOSTED_TEXT_PROVIDERS, TEXT_PROVIDERS
from chat.providers import ChatProviderError
logger = logging.getLogger(__name__)

def _lock_owner_filenames(owner_sub):
    # All generation and rename writes take the same transaction-scoped lock.
    # Acquire only after inference; no provider calls while the lock is held.
    # PostgreSQL is the platform database. Other backends retain best-effort
    # display-name allocation; opaque storage keys always remain independent.
    if connection.vendor == 'postgresql':
        key = int.from_bytes(hashlib.sha256(
            ('artifact-filenames:' + owner_sub).encode('utf-8')).digest()[:8],
            'big', signed=True)
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(%s)', [key])


def serialize(a):
    return {'id': a.pk, 'filename': a.filename, 'format': a.format, 'byte_size': a.byte_size,
            'conversation_id': a.conversation_id, 'created_at': a.created_at.isoformat(),
            'download_path': f'/api/artifacts/{a.pk}/download/'}

@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@limit_inflight('generation_sync', 'SYNC_GENERATION_ACTIVE', 'SYNC_GENERATION_GLOBAL_ACTIVE')
def artifacts(request):
    owner_sub = request.user.sub
    if request.method == 'GET':
        items = GeneratedArtifact.objects.filter(owner_sub=owner_sub)
        conversation_id = request.query_params.get('conversation_id')
        if conversation_id:
            if not conversation_id.isdecimal():
                return Response({'detail': 'Invalid conversation_id'}, status=400)
            items = items.filter(conversation_id=int(conversation_id))
        return Response({'artifacts': [serialize(a) for a in items[:100]]})

    prompt = request.data.get('prompt', '')
    provider = request.data.get('provider', 'ollama')
    output_format = request.data.get('format', 'auto')
    cid = request.data.get('conversation_id')
    reference_role = str(request.data.get('reference_role','style'))
    character_lock = str(request.data.get('character_lock','false')).lower() in ('true','1','yes')
    character_id = str(request.data.get('character_id','')).strip()
    if reference_role not in ROLE_PROMPTS:
        return Response({'detail':'Unknown reference role.'},status=400)
    profile = None
    if character_id:
        if not character_id.isdecimal():
            return Response({'detail':'Invalid character profile ID.'},status=400)
        profile = get_object_or_404(CharacterProfile,pk=int(character_id),owner_sub=owner_sub)
    if character_lock and not (profile or any(f.name.lower().endswith(('.png','.jpg','.jpeg','.webp')) for f in request.FILES.getlist('files'))):
        return Response({'detail':'Character lock requires an image upload or saved character profile.'},status=400)
    identity_prompt = ROLE_PROMPTS['identity' if character_lock else reference_role]
    anchor_prompt = ('\nReference role: '+identity_prompt + ('\n'+LOCK_PROMPT if character_lock else '')) if (profile or request.FILES.getlist('files')) else ''
    if profile and profile.description:
        anchor_prompt += '\nCharacter profile '+profile.name+': '+profile.description
    if not isinstance(prompt, str) or not 5 <= len(prompt.strip()) <= 2500:
        return Response({'detail': 'Prompt must be 5–2500 characters.'}, status=400)
    if provider not in TEXT_PROVIDERS:
        return Response({'detail': 'Unsupported artifact provider.'}, status=400)
    if not isinstance(output_format, str) or output_format not in set(FORMAT_EXT) | {'auto', 'video', 'video_clip', 'video_reel'}:
        return Response({'detail': 'Unknown artifact format.'}, status=400)
    if provider == 'openai' and not is_openai_configured() and not (output_format in {'video','video_clip','video_reel'} and (request.FILES.getlist('files') or profile)):
        return Response({'detail': 'OpenAI API key is not configured.'}, status=400)
    try:
        output_format, supplied_filename = resolve_output_format(prompt.strip(), output_format, request.data.get('filename', ''))
        validate_provider_format(provider, output_format)
    except (FilenameError, ArtifactGenerationError) as exc:
        return Response({'detail': str(exc)}, status=400)
    conversation = None
    if cid not in (None, ''):
        if isinstance(cid, bool) or not str(cid).isdecimal():
            return Response({'detail': 'Invalid conversation_id.'}, status=400)
        conversation = get_object_or_404(Conversation, pk=int(cid), owner_sub=owner_sub)
    captured_title = []
    try:
        if output_format in {'video', 'video_clip', 'video_reel'}:
            video_mode = 'video_reel' if output_format == 'video' else output_format
            try:
                duration = int(request.data.get('duration', '30' if video_mode=='video_reel' else '8'))
            except (ValueError, TypeError):
                return Response({'detail': 'Invalid video duration.'}, status=400)
            files = request.FILES.getlist('files')
            if profile and files:
                return Response({'detail':'For motion video, choose either a saved character profile or uploaded still images (not both).'},status=400)
            if len(files)>3:
                return Response({'detail': 'Maximum 3 image references for videos.'}, status=400)
            stills = []
            for uploaded in files:
                if not uploaded.name.lower().endswith(('.png','.jpg','.jpeg','.webp')):
                    return Response({'detail': 'Video builder currently accepts PNG/JPG/WebP image references only.'}, status=400)
                stills.append(uploaded.read(8*1024*1024+1))
            if profile:
                with profile.image.open('rb') as handle:
                    stills.insert(0,handle.read(8*1024*1024+1))
            if not stills:
                if provider != 'openai':
                    return Response({'detail': 'Without reference images, choose OpenAI to generate a still image first, or attach an image with Ollama.'}, status=400)
                _, generated_still = create_artifact(prompt.strip()+anchor_prompt, 'openai', 'image')
                stills = [generated_still]
            fmt, binary = 'video', build_video(stills, video_mode, duration)
        else:
            effective_format = output_format
            uploads = request.FILES.getlist('files')
            if profile and len(uploads)>2:
                return Response({'detail':'Saved character anchor plus a maximum of two other references are allowed.'},status=400)
            generation_prompt, image_references = prepare_references(
                uploads, provider, effective_format, prompt.strip()+anchor_prompt)
            if profile:
                with profile.image.open('rb') as handle:
                    anchor_bytes=handle.read(8*1024*1024+1)
                if effective_format == 'image':
                    if provider != 'openai':
                        return Response({'detail':'Reference-guided image editing currently requires OpenAI.'},status=400)
                    image_references=[(profile.name,anchor_bytes)] + image_references[:2]
                else:
                    generation_prompt += '\nSaved character profile: '+profile.name+' ('+profile.description+'). Image anchor cannot be interpreted by a text-only generator.'
            with capture_generated_title(enabled=not bool(supplied_filename)) as captured_title:
                fmt, binary = create_artifact(
                    generation_prompt, provider, effective_format, image_references=image_references,
                    constraint_prompt=prompt.strip())
    except VideoBuildError as exc:
        return Response({'detail': str(exc)}, status=422)
    except ReferenceError as exc:
        return Response({'detail': str(exc)}, status=400)
    except ArtifactGenerationError as exc:
        return Response({'detail': str(exc)}, status=422)
    except ChatProviderError as exc:
        if provider in HOSTED_TEXT_PROVIDERS:
            return Response({'detail': str(exc)}, status=503)
        logger.exception('Artifact generation failed')
        return Response({'detail': 'Generation failed. See backend logs for details.'}, status=503)
    except Exception:
        logger.exception('Artifact generation failed')
        return Response({'detail': 'Generation failed. See backend logs for details.'}, status=503)
    if len(binary) > 15 * 1024 * 1024:
        return Response({'detail': 'Generated file exceeds the 15 MiB limit.'}, status=422)
    extension = 'mp4' if fmt == 'video' else FORMAT_EXT[fmt]
    storage_name = f'generated-{uuid.uuid4().hex}.{extension}'
    try:
        filename = generated_filename(prompt.strip(), extension, supplied=supplied_filename, binary=binary,
                                      title=captured_title[0] if captured_title else '')
    except FilenameError as exc:
        return Response({'detail': str(exc)}, status=422)
    # Allocate a readable owner-local name and save under an opaque key.
    with transaction.atomic():
        _lock_owner_filenames(owner_sub)
        owned = GeneratedArtifact.objects.filter(owner_sub=owner_sub)
        try:
            filename = available_filename(filename, lambda name: owned.filter(filename__iexact=name).exists())
        except FilenameError as exc:
            return Response({'detail': str(exc)}, status=409)
        item = GeneratedArtifact(owner_sub=owner_sub, conversation=conversation, prompt=prompt.strip(),
                                 filename=filename, format=fmt, provider=provider, byte_size=len(binary))
        item.content.save(storage_name, ContentFile(binary), save=True)
    return Response({'artifact': serialize(item)}, status=201)

@api_view(['GET', 'PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
def artifact_detail(request, pk):
    a = get_object_or_404(GeneratedArtifact, pk=pk, owner_sub=request.user.sub)
    if request.method == 'PATCH':
        if not isinstance(request.data, Mapping) or set(request.data.keys()) != {'filename'}:
            return Response({'detail': 'Only filename may be changed.'}, status=400)
        extension = 'mp4' if a.format == 'video' else FORMAT_EXT.get(a.format)
        if extension is None:
            return Response({'detail': 'This legacy format cannot be renamed.'}, status=400)
        try:
            filename = validate_filename(request.data['filename'], extension)
        except FilenameError as exc:
            return Response({'detail': str(exc)}, status=400)
        with transaction.atomic():
            _lock_owner_filenames(request.user.sub)
            if GeneratedArtifact.objects.filter(owner_sub=request.user.sub, filename__iexact=filename).exclude(pk=a.pk).exists():
                return Response({'detail': 'An artifact with that filename already exists.'}, status=409)
            if not GeneratedArtifact.objects.filter(pk=a.pk, owner_sub=request.user.sub).update(filename=filename):
                return Response({'detail': 'Artifact no longer exists.'}, status=404)
        a.filename = filename
        return Response({'artifact': serialize(a)})
    if request.method == 'DELETE':
        a.content.delete(save=False)
        a.delete()
        return Response(status=204)
    return Response({'artifact': serialize(a)})

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def download_artifact(request, pk):
    a = get_object_or_404(GeneratedArtifact, pk=pk, owner_sub=request.user.sub)
    if not a.content:
        return Response({'detail':'Artifact file is missing.'}, status=404)
    try:
        return FileResponse(a.content.open('rb'), as_attachment=True, filename=a.filename,
                            content_type='application/octet-stream')
    except OSError:
        return Response({'detail':'Artifact file is unavailable.'}, status=404)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def preview_artifact(request, pk):
    """Preview text-only excerpts of Office files, authenticated and owner-scoped.

    Image/PDF/code previews use authenticated downloads on the frontend.
    This endpoint never returns executable HTML or raw office archives.
    """
    a = get_object_or_404(GeneratedArtifact, pk=pk, owner_sub=request.user.sub)
    if a.format not in {'word', 'excel', 'powerpoint'}:
        return Response({'detail': 'Use download endpoint for this file format.'}, status=400)
    if not a.content:
        return Response({'detail': 'Artifact file missing.'}, status=404)
    try:
        import io
        file_bytes = a.content.open('rb').read(15 * 1024 * 1024 + 1)
        if len(file_bytes) > 15 * 1024 * 1024:
            return Response({'detail': 'Preview size limit exceeded.'}, status=413)
        if a.format == 'word':
            from docx import Document
            d = Document(io.BytesIO(file_bytes))
            chunks = [p.text for p in d.paragraphs if p.text.strip()]
            for table in d.tables[:15]:
                for row in table.rows[:60]:
                    chunks.append(' | '.join(cell.text for cell in row.cells))
        elif a.format == 'excel':
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=False)
            chunks = []
            for ws in wb.worksheets[:8]:
                chunks.append('SHEET: ' + ws.title)
                for row in ws.iter_rows(max_row=100, max_col=25, values_only=True):
                    values = [str(v) if v is not None else '' for v in row]
                    if any(values): chunks.append(' | '.join(values))
            wb.close()
        else:
            from pptx import Presentation
            p = Presentation(io.BytesIO(file_bytes))
            chunks = []
            for n, slide in enumerate(p.slides[:40], 1):
                chunks.append('SLIDE ' + str(n))
                for shape in slide.shapes:
                    if shape.has_text_frame and shape.text.strip():
                        chunks.append(shape.text)
        preview = '\n'.join(chunks)
        return Response({'kind': 'text', 'text': preview[:60000], 'truncated': len(preview)>60000,
                         'note': 'Content outline only; layout, images, charts, and styles may not appear.'})
    except Exception:
        logger.exception('Artifact preview failed')
        return Response({'detail': 'This artifact could not be previewed. Download it to open in its native application.'}, status=422)
