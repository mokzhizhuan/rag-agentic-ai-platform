from io import BytesIO
from pathlib import Path
from docx import Document as WordDocument
from pypdf import PdfReader
from .embeddings import embed, config
from .models import KnowledgeChunk
from . import document_layout
from .structured_ingestion import column_names, extract_structured, with_columns
from django.db import transaction
from .advanced_chunking import STRATEGIES, MAX_UNITS, advanced_chunks, sentence_units
from ai_frameworks.langchain_splitter import (
    split_text_langchain,
)
from ai_frameworks.llamaindex_splitter import (
    split_text_llamaindex,
)

def extract(filename, binary):
    suffix = Path(filename).suffix.lower()
    if suffix == '.pdf':
        reader = PdfReader(BytesIO(binary))
        return [(i+1, page.extract_text() or '') for i, page in enumerate(reader.pages)]
    if suffix == '.docx':
        doc = WordDocument(BytesIO(binary))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(' | '.join(c.text for c in row.cells))
        return [(None, '\n'.join(parts))]
    if suffix in ('.txt','.md'):
        return [(None,binary.decode('utf-8-sig'))]
    raise ValueError('Unsupported document format')


MAX_ROWS = 300


def docx_pages(binary):
    """[(page, text, metadata)]: the text, then each table row together with its column names."""
    doc, rows = WordDocument(BytesIO(binary)), []
    parts = [p.text for p in doc.paragraphs]
    for number, table in enumerate(doc.tables, 1):
        cells = [[c.text for c in row.cells] for row in table.rows]
        names = column_names(cells[0]) if cells else None
        if names and len(rows) + len(cells) <= MAX_ROWS:
            rows += [(None, document_layout.row_text(names, row), {"source": dict(kind="table_row", table=number, row=n, **with_columns(names, row))})
                     for n, row in enumerate(cells[1:], 2) if any(v.strip() for v in row)]
        else:
            parts += [' | '.join(row) for row in cells]
    return [page for page in [(None, '\n'.join(parts), {}), *rows] if page[1].strip()]


def row_pages(filename, binary):
    """Spreadsheet rows together with their column names, so that a number can be told from its neighbour."""
    named = lambda source: source.get("headers") and document_layout.row_text(source["headers"], source["cells"])
    return [(page, named(metadata["source"]) or text, metadata) for page, text, metadata in extract_structured(filename, binary)]


def extract_pages(filename, binary):
    """[(page, text, metadata)] for a PDF or picture, with tables and scanned pages when switched on."""
    picture = Path(filename).suffix.lower() in document_layout.PICTURES
    native = [] if picture else extract(filename, binary)
    if not document_layout.enabled():
        if picture:
            raise ValueError("Pictures need text recognition, which is switched off on this server.")
        return [(page, text, {}) for page, text in native]
    try:
        return document_layout.pages(filename, binary, native)
    except ValueError:
        # Ordinary text stays usable when only the extra layout step fails.
        if picture or not all(len(text.strip()) >= 40 for _, text in native):
            raise
        return [(page, text, {}) for page, text in native]


def split_text(text, size=1000, overlap=160):
    text=' '.join(text.split())
    if not text: return []
    chunks=[]; start=0
    while start < len(text):
        end=min(start+size,len(text))
        if end < len(text):
            boundary=text.rfind(' ',start+size//2,end)
            if boundary>start: end=boundary
        chunks.append(text[start:end])
        if end==len(text):break
        start=max(start+1,end-overlap)
    return chunks



@transaction.atomic
def ingest_document(doc, binary):

    engine = doc.ingestion_engine

    if engine not in ("custom", "langchain", "llamaindex"):
        raise ValueError(
            "Unsupported ingestion framework."
        )

    strategy = doc.chunking_strategy
    if strategy not in STRATEGIES or (strategy != "standard" and engine != "custom"):
        raise ValueError("Unsupported chunking strategy for ingestion framework")
    parts = []
    suffix = Path(doc.filename).suffix.lower()
    structured = suffix in (".csv", ".xlsx") or (strategy != "standard" and suffix in (".pdf", ".docx"))
    layout = strategy == "standard" and suffix in (".pdf", *document_layout.PICTURES)
    pages = row_pages(doc.filename, binary) if structured else extract_pages(doc.filename, binary) if layout else docx_pages(binary) if suffix == ".docx" else [(page, text, {}) for page, text in extract(doc.filename, binary)]
    # PDF icons and emoji can be extracted as NUL, which PostgreSQL text rejects.
    pages = [(page, text.replace('\x00', ''), source) for page, text, source in pages]
    if strategy != "standard":
        planned = [(page, text, source, sentence_units(text)) for page, text, source in pages]
        if sum(len(spans) for _, _, _, spans in planned) > MAX_UNITS:
            raise ValueError("Advanced chunking unit limit exceeded")
        for page, text, source, spans in planned:
            parts.extend((page, chunk, {**metadata, **source}) for chunk, metadata in advanced_chunks(text, strategy, embed, spans=spans))
    for page, text, source in (pages if strategy == "standard" else []):

        if (source.get("source") or {}).get("kind") == "table_row":
            chunks = [text[:4000]]  # A row stays whole, so a value is never cut from its column.

        elif engine == "langchain":
            chunks = split_text_langchain(text)

        elif engine == "llamaindex":
            chunks = split_text_llamaindex(text)

        else:
            chunks = split_text(text)

        for chunk in chunks:
            parts.append((page, chunk, source))

    if not parts:
        raise ValueError(
            "Document contains no extractable text "
            "(scanned PDFs require OCR)"
        )

    if len(parts) > 500:
        raise ValueError(
            "Document exceeds 500 chunks."
        )

    provider, model = config()

    idx = 0

    for batch_start in range(
        0,
        len(parts),
        12,
    ):

        batch = parts[
            batch_start:batch_start + 12
        ]

        vectors = embed([
            text for _, text, _ in batch
        ])

        if len(vectors) != len(batch):
            raise ValueError("Unexpected embedding count")
        KnowledgeChunk.objects.bulk_create([
            KnowledgeChunk(
                document=doc,
                index=batch_start + i,
                page=page,
                text=text,
                embedding=vector,
                chunk_metadata=metadata,
            )

            for i, ((page, text, metadata), vector)
            in enumerate(zip(batch, vectors))
        ])

        idx += len(batch)

    doc.chunk_count = idx
    doc.embedding_provider = provider
    doc.embedding_model = model
    doc.status = "ready"
    doc.error = ""

    doc.save(update_fields=[
        "chunk_count",
        "embedding_provider",
        "embedding_model",
        "status",
        "error",
    ])
