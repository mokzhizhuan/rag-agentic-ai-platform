"""What a saved answer may still show when it is opened again. Saved rows are never changed."""
from core.access import may_read_documents

from .models import KnowledgeChunk, KnowledgeDocument
from .query_profile import language

_WITHHELD = {
    "en": "This answer is hidden because a document it quotes is no longer available to you. Ask again to get a current answer.",
    "zh": "此回答引用的文档您已无法查看，因此不再显示。请重新提问以获取最新回答。",
    "ja": "この回答が引用している文書を現在は参照できないため、表示していません。もう一度質問すると最新の回答が得られます。",
    "ko": "이 답변이 인용한 문서를 더 이상 볼 수 없어 표시하지 않습니다. 다시 질문하면 최신 답변을 받을 수 있습니다.",
}


def reopen(owner, answers):
    """[(text, sources, copied)] -> [(text, sources)].

    ``copied`` answers repeat document text word for word, so they go when a cited document
    goes. Other answers keep their text, without the excerpts. Nobody who may not read
    documents gets either. A source whose passage was replaced is marked as changed.
    """
    answers = list(answers)
    cited = [s for _, sources, _ in answers for s in sources or () if _stored(s)]
    if not cited:
        return [(text, sources) for text, sources, _ in answers]
    allowed = may_read_documents(owner)
    ready = set(KnowledgeDocument.objects.filter(owner_sub=owner, status="ready", pk__in={s["document_id"] for s in cited}).values_list("pk", flat=True)) if allowed else set()
    passages = set(KnowledgeChunk.objects.filter(document_id__in=ready, pk__in={s["chunk_id"] for s in cited if s.get("chunk_id")}).values_list("pk", "document_id"))
    result = []
    for text, sources, copied in answers:
        shown = [_source(s, ready, passages) for s in sources or ()]
        gone = any(s.get("availability") == "removed" for s in shown)
        result.append((_WITHHELD[language(text)] if gone and (copied or not allowed) else text, shown))
    return result


def _stored(source):
    return isinstance(source, dict) and type(source.get("document_id")) is int and source["document_id"] > 0  # Attachments and web pages have no stored document.


def _source(source, ready, passages):
    if not _stored(source):
        return source
    if source["document_id"] not in ready:
        return {k: v for k, v in source.items() if k not in ("excerpt", "path")} | dict(availability="removed")
    if source.get("chunk_id") and (source["chunk_id"], source["document_id"]) not in passages:
        return dict(source, availability="changed")
    return source


def messages(owner, rows):
    """The same rows with only what may still be read. In memory; nothing is saved."""
    rows = list(rows)
    copied = lambda m: any(isinstance(s, dict) and s.get("retrieval_profile") == "research" for s in m.sources or ())
    for m, (text, sources) in zip(rows, reopen(owner, [(m.content, m.sources, copied(m)) for m in rows])):
        m.content, m.sources = text, sources
    return rows
