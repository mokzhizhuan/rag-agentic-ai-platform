import logging
from pathlib import Path
from django.db.models import Q
from pgvector.django import CosineDistance
from rest_framework.exceptions import ValidationError
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from .models import KnowledgeDocument, KnowledgeChunk
from .embeddings import embed, config
from connectors.access import enforce
from .ingest import ingest_document
from django.db import transaction
from core.quotas import check_ingestion, enabled as quotas_enabled, limit_inflight
from core.office_upload_security import validate_office_archive

log=logging.getLogger(__name__)
ALLOWED={'.pdf','.docx','.txt','.md','.csv','.xlsx','.png','.jpg','.jpeg'}
MAX_UPLOAD=10*1024*1024


def _origin(d):
    """Which connected source a document was copied from. Never a server path or address."""
    item = getattr(d, 'source_item', None)
    if item is None:
        return None
    from connectors.sources import load
    try:
        name = load().get(item.connection.source, {}).get('name', item.connection.source)
    except ValueError:
        name = item.connection.source
    return {'name': name, 'file': item.external_id}


def serialize(d):
    return {
        'id': d.pk,
        'filename': d.filename,
        'byte_size': d.byte_size,
        'status': d.status,
        'error': d.error,
        'chunk_count': d.chunk_count,
        'embedding_provider': d.embedding_provider,
        'embedding_model': d.embedding_model,
        'ingestion_engine': d.ingestion_engine,
        'chunking_strategy': d.chunking_strategy,
        'created_at': d.created_at.isoformat(),
        'source': _origin(d),
    }



# Upload preflight checks run BEFORE a document row or stored file is created.
# Files from different users are intentionally not compared.
def _validate_uploaded_binary(filename, binary):
    from io import BytesIO
    from zipfile import ZipFile, BadZipFile

    extension = Path(filename).suffix.lower()
    if not binary:
        return 'The uploaded file is empty.'
    if extension in ('.docx', '.xlsx'):
        try:
            validate_office_archive(binary)
        except Exception:
            return 'Invalid or oversized Office archive.'
    if extension in ('.csv', '.xlsx'):
        try:
            from .structured_ingestion import extract_structured
            extract_structured(filename, binary)
        except Exception:
            return 'Invalid, empty or oversized spreadsheet document.'
    elif extension == '.pdf':
        if not binary.startswith(b'%PDF-'):
            return 'Invalid PDF: the file is not a PDF document.'
        try:
            from pypdf import PdfReader
            reader = PdfReader(BytesIO(binary), strict=False)
            if reader.is_encrypted or len(reader.pages) > 500:
                return 'Encrypted PDF or page limit exceeded.'
            if not reader.pages:
                return 'Invalid PDF: no pages were found.'
            # Check that the PDF page tree is readable before storing the file.
            for page in reader.pages:
                _ = page.mediabox
        except Exception:
            return 'Invalid or damaged PDF document.'
    elif extension in ('.png', '.jpg', '.jpeg'):
        if not binary.startswith(b'\x89PNG\r\n\x1a\n' if extension == '.png' else b'\xff\xd8\xff'):
            return 'Invalid picture: the content is not a PNG or JPEG file.'
    elif extension == '.docx':
        if not binary.startswith(b'PK\x03\x04'):
            return 'Invalid DOCX: the file is not a Word document.'
        try:
            with ZipFile(BytesIO(binary)) as archive:
                names = set(archive.namelist())
                if '[Content_Types].xml' not in names or 'word/document.xml' not in names:
                    return 'Invalid DOCX: required Word document parts are missing.'
                # Avoid feeding obviously malformed or extremely inflated archives to
                # python-docx. Valid Word files may include embedded media.
                if len(names) > 2000 or sum(x.file_size for x in archive.infolist()) > 100 * 1024 * 1024:
                    return 'Invalid DOCX: archive exceeds document safety limits.'
                if archive.testzip() is not None:
                    return 'Invalid DOCX: archive contains corrupt data.'
            from docx import Document
            Document(BytesIO(binary))
        except Exception:
            return 'Invalid or damaged DOCX document.'
    return None


def _matching_document(owner_sub, binary):
    """Find an existing identical, readable user document (no schema migration).

    Compare SHA-256 digests, not names. Read existing storage in bounded chunks;
    avoid exposing any other user's documents. The input is capped at 10 MB.
    """
    import hashlib
    digest = hashlib.sha256(binary).digest()
    candidates = KnowledgeDocument.objects.filter(
        owner_sub=owner_sub, byte_size=len(binary), status='ready'
    ).only('id', 'file', 'filename').order_by('id')
    for existing in candidates.iterator():
        if not existing.file:
            continue
        try:
            stored_hash = hashlib.sha256()
            with existing.file.open('rb') as stored:
                for chunk in iter(lambda: stored.read(65536), b''):
                    stored_hash.update(chunk)
            if stored_hash.digest() == digest:
                return existing
        except (OSError, ValueError):
            # An unavailable old storage object cannot be compared; don't prevent
            # the new upload simply because an old file has gone missing.
            log.warning('Could not check existing document %s for duplicate upload', existing.pk)
    return None



@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@limit_inflight('ingestion', 'INGESTION_ACTIVE', 'INGESTION_GLOBAL_ACTIVE')
def documents(request):

    sub = request.user.sub

    # SECTION 1 - Retrieve existing documents
    if request.method == 'GET':
        enforce(sub)

        qs = KnowledgeDocument.objects.filter(
            owner_sub=sub
        ).select_related('source_item__connection').order_by('-created_at')

        return Response({
            'documents': [
                serialize(d) for d in qs[:100]
            ]
        })

    # SECTION 2 - Validate ingestion framework
    ingestion_engine = request.data.get(
        'ingestion_engine',
        'custom'
    )

    if ingestion_engine not in (
        'custom',
        'langchain',
        'llamaindex',
    ):
        return Response(
            {'detail': 'Unsupported ingestion framework'},
            status=400
        )

    strategy = request.data.get("chunking_strategy", "standard")
    if strategy not in ("standard", "semantic", "hierarchical") or (strategy != "standard" and ingestion_engine != "custom"):
        return Response({"detail": "Unsupported chunking strategy for ingestion framework"}, status=400)

    # SECTION 3 - Validate uploaded file
    upload = request.FILES.get('file')

    if not upload:
        return Response(
            {'detail': 'Choose a file'},
            status=400
        )

    filename = Path(upload.name).name[:255]

    if Path(filename).suffix.lower() not in ALLOWED:
        return Response(
            {'detail': 'Allowed: PDF, DOCX, TXT, MD, CSV, XLSX, PNG, JPG'},
            status=400
        )

    if upload.size > MAX_UPLOAD:
        return Response(
            {'detail': '10 MB upload limit'},
            status=400
        )

    binary = upload.read(MAX_UPLOAD + 1)

    if len(binary) > MAX_UPLOAD:
        return Response(
            {'detail': '10 MB upload limit'},
            status=400
        )

    # SECTION 4 - Binary validation
    invalid = _validate_uploaded_binary(
        filename,
        binary
    )

    if invalid:
        return Response(
            {'detail': invalid},
            status=status.HTTP_400_BAD_REQUEST
        )

    # SECTION 5 - Duplicate document protection
    existing = _matching_document(sub, binary)

    if existing is not None:
        return Response({
            'detail':
                'This document already exists in your Knowledge Base.',
            'existing_document_id': existing.pk,
            'existing_filename': existing.filename,
        }, status=status.HTTP_409_CONFLICT)

    # SECTION 6 - Create document record
    doc = KnowledgeDocument(
        owner_sub=sub,
        filename=filename,
        byte_size=len(binary),
        ingestion_engine=ingestion_engine,
        chunking_strategy=strategy,
    )

    from django.core.files.base import ContentFile

    with transaction.atomic():
        check_ingestion(sub, len(binary))
        doc.file.save(
            filename,
            ContentFile(binary),
            save=True
        )

    # SECTION 7 - Document ingestion
    try:

        ingest_document(doc, binary)

    except Exception as exc:

        log.exception(
            'Knowledge ingestion failed for document %s',
            doc.pk
        )

        doc.chunks.all().delete()

        doc.status = 'failed'

        doc.error = (
            str(exc)
            if isinstance(exc, ValueError)
            else 'Indexing failed; check backend logs and embedding model configuration'
        )

        doc.chunk_count = 0

        doc.save(update_fields=[
            'status',
            'error',
            'chunk_count'
        ])

    # SECTION 8 - Return upload result
    return Response(
        serialize(doc),
        status=status.HTTP_201_CREATED
    )


@api_view(['GET','DELETE'])
@permission_classes([IsAuthenticated])
def document_detail(request,pk):
    doc=KnowledgeDocument.objects.filter(pk=pk,owner_sub=request.user.sub).first()
    if doc is None: return Response({'detail':'Not found'},status=404)
    if request.method=='GET': return Response(serialize(doc))
    if quotas_enabled() and doc.status == 'processing':
        return Response({'detail':'Document is still processing.'}, status=409)
    storage=doc.file.storage; name=doc.file.name
    doc.delete()
    if name:storage.delete(name)
    return Response(status=204)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def passage(request, pk, chunk_id):
    """Where a cited passage comes from: page, table row and how it was read."""
    enforce(request.user.sub)
    chunk = KnowledgeChunk.objects.select_related('document').filter(
        pk=chunk_id, document_id=pk, document__owner_sub=request.user.sub, document__status='ready').first()
    if chunk is None:
        return Response({'detail': 'Not found'}, status=404)
    source = (chunk.chunk_metadata or {}).get('source') or {}
    keep = ('kind', 'table', 'row', 'worksheet', 'headers', 'cells', 'method', 'language', 'confidence', 'continued', 'doubtful', 'doubtful_cells')
    return Response({'document_id': pk, 'chunk_id': chunk.pk, 'filename': chunk.document.filename, 'page': chunk.page, 'text': chunk.text,
                     **{k: source[k] for k in keep if k in source}, 'has_picture': _pictured(chunk)})


def _pictured(chunk):
    return Path(chunk.document.filename).suffix.lower() in ('.pdf', '.png', '.jpg', '.jpeg') and chunk.page is not None and bool(chunk.document.file)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def passage_picture(request, pk, chunk_id):
    """The cited page as a picture, with the cited area outlined."""
    enforce(request.user.sub)
    from django.http import HttpResponse
    from . import document_layout
    chunk = KnowledgeChunk.objects.select_related('document').filter(
        pk=chunk_id, document_id=pk, document__owner_sub=request.user.sub, document__status='ready').first()
    if chunk is None or not _pictured(chunk):
        return Response({'detail': 'Not found'}, status=404)
    source = (chunk.chunk_metadata or {}).get('source') or {}
    try:
        with chunk.document.file.open('rb') as stored:
            picture = document_layout.preview(chunk.document.filename, stored.read(MAX_UPLOAD + 1), chunk.page, source.get('box'), source.get('turned', 0))
    except (OSError, ValueError):
        return Response({'detail': 'This page could not be shown.'}, status=422)
    response = HttpResponse(picture, content_type='image/png')
    response['Cache-Control'], response['X-Content-Type-Options'] = 'private, no-store', 'nosniff'
    return response


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
@limit_inflight('ingestion', 'INGESTION_ACTIVE', 'INGESTION_GLOBAL_ACTIVE')
def reindex(request):
    """Report outdated documents, or update one per request so each call stays short."""
    from . import reindex as service
    if request.method == 'POST':
        try:
            service.reindex_next(request.user.sub)
        except ValidationError:
            return Response({'detail': 'Could not update the search index. Check that the embedding model is installed.'}, status=503)
    return Response({'model': config()[1], 'outdated': service.outdated(request.user.sub).count()})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def semantic_search(request):
    query=request.data.get('query','')
    if not isinstance(query,str) or not (2<=len(query.strip())<=1000):
        return Response({'detail':'Query must have 2-1000 characters'},status=400)
    provider,model=config()
    enforce(request.user.sub)
    base=KnowledgeChunk.objects.filter(document__owner_sub=request.user.sub,
        document__status='ready',document__embedding_provider=provider,
        document__embedding_model=model)
    if not base.exists():return Response({'results':[],'model':model})
    from rest_framework.exceptions import ValidationError
    try: vector=embed([query.strip()])[0]
    except ValidationError as exc:return Response(exc.detail,status=503)
    # Models with different vector lengths cannot be compared: only same model above.
    matches=base.select_related('document').annotate(distance=CosineDistance('embedding',vector)).order_by('distance','pk')[:5]
    return Response({'model':model,'results':[
        {'document_id':c.document_id,'filename':c.document.filename,'page':c.page,
         'text':c.text,'similarity':round(1-float(c.distance),4)} for c in matches]})
