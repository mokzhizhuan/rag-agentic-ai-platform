
import json


MAX_QUESTION_CHARS = 1000
MAX_PASSAGES = 4
MAX_PASSAGE_CHARS = 1200
MAX_REQUEST_CHARS = 8000

NO_EVIDENCE_ANSWER = (
    "I could not find enough information "
    "in your uploaded documents to answer that."
)


def build_rag_context(
    question: str,
    passages: list[dict],
) -> tuple[str, list[dict]]:
    """Build a bounded request from authorized passages."""

    if not isinstance(question, str):
        raise ValueError("Question must be text.")

    question = question.strip()

    if not 2 <= len(question) <= MAX_QUESTION_CHARS:
        raise ValueError(
            "Question must contain 2-1000 characters."
        )

    if not isinstance(passages, list):
        raise ValueError("Invalid source passages.")

    evidence = []
    sources = []

    for passage in passages[:MAX_PASSAGES]:

        if not isinstance(passage, dict):
            raise ValueError("Invalid source passage.")

        text = passage.get("text")

        if not isinstance(text, str):
            raise ValueError("Invalid source text.")

        text = text.strip()[:MAX_PASSAGE_CHARS]

        if not text:
            continue

        citation = len(evidence) + 1

        evidence.append({
            "citation": citation,
            "text": text,
        })

        sources.append({
            "citation": citation,
            "document_id": passage["document_id"],
            "filename": passage["filename"],
            "page": passage["page"],
            "chunk_index": passage["chunk_index"],
            "similarity": passage["similarity"],
            "excerpt": text[:600],
        })

    if not evidence:
        return "", []

    payload = {
        "question": question,
        "source_passages": evidence,
    }

    request_text = json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False,
        indent=2,
    )

    if len(request_text) > MAX_REQUEST_CHARS:
        raise ValueError(
            "RAG context exceeds the permitted limit."
        )

    return request_text, sources
