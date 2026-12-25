"""Research answers for the assistant. Progress is streamed; draft text never is."""
import os

from . import adaptive_agent, ai_search, governance
from .embeddings import config
from .grounding import ABSTENTION
from .models import KnowledgeDocument
from .query_profile import language
from .retrieval import RetrievalError

MAX_DOCUMENTS = 200
STAGES = dict(plan="Planning the search...", retrieve="Searching your documents...", grade="Checking the evidence...",
              compare="Comparing sources...", generate="Writing and checking the answer before showing it...",
              verify="Checking citations...")
_TEXT = {
    "en": ("I could not find enough evidence in your documents to answer that.",
           "Your documents disagree. Both statements are shown:", "These dates may explain it:", "Not found in your documents:"),
    "zh": ("您的文档中没有足够的依据来回答这个问题。", "您的文档内容相互矛盾，以下同时列出双方的说法：", "可能与以下年份有关：", "文档中未找到："),
    "ja": ("文書の中に、この質問に答えるための十分な根拠が見つかりませんでした。", "文書の記載が食い違っています。両方を示します：",
           "次の年が関係している可能性があります：", "文書内に見つかりませんでした："),
    "ko": ("문서에서 이 질문에 답할 근거를 충분히 찾지 못했습니다.", "문서의 내용이 서로 다릅니다. 두 내용을 모두 표시합니다:",
           "다음 연도와 관련이 있을 수 있습니다:", "문서에서 찾지 못함:"),
}


def enabled():
    return os.getenv("RAG_RESEARCH_MODE", "1") == "1"


def compose(question, result):
    """The message shown to the user: verified lines plus fixed wording in the question's language."""
    nothing, disagree, dates, missing = _TEXT[language(question)]
    if result["answer"] in (None, "", ABSTENTION):
        return nothing
    lines = [result["answer"]]
    if result["conflicts"]:
        lines.insert(0, disagree)
        years = sorted({y for c in result["conflicts"] for y in c["years"]})
        if years:
            lines.append(f"{dates} {', '.join(years)}")
    if result["unanswered"] and len(result["questions"]) > 1 and result["status"] != "excerpt":
        lines.append(f"{missing} {'; '.join(result['unanswered'])}")
    return "\n".join(lines)


def sources(result):
    """Only passages the answer cites, with the path that led to each one."""
    rows = {r["chunk_id"]: r for r in result["evidence"]}
    disputed = {s["chunk_id"] for c in result["conflicts"] for s in c["statements"]}
    names = {pk: r["filename"] for pk, r in rows.items()}
    return [dict(document_id=rows[c["chunk_id"]]["document_id"], filename=c["filename"], page=c["page"],
                 chunk_index=rows[c["chunk_id"]]["chunk_index"], chunk_id=c["chunk_id"], citation_id=c["citation_id"],
                 excerpt=rows[c["chunk_id"]]["text"][:2000], similarity=None,
                 rerank_score=round(rows[c["chunk_id"]]["score"], 4), retrieval_profile="research",
                 conflict=c["chunk_id"] in disputed,
                 path=[dict(filename=names[s["chunk_id"]], entity=s["entity"])
                       for s in rows[c["chunk_id"]].get("path") or () if s["chunk_id"] in names])
            for c in result["citations"]]


def documents(owner):
    """The owner's searchable documents, newest first."""
    provider, model = config()
    if provider != "ollama":
        raise RetrievalError("Research needs local embeddings.")
    return list(KnowledgeDocument.objects.filter(owner_sub=owner, status="ready", embedding_provider=provider,
                                                 embedding_model=model).order_by("-pk").values_list("pk", flat=True)[:MAX_DOCUMENTS])


def nothing_found(question):
    return _TEXT[language(question)][0]


def stream(question, owner):
    """Yield ("status", message) while working, then ("result", outcome)."""
    ids = documents(owner)
    if not ids:
        yield "result", dict(answer=nothing_found(question), sources=[], status="no_evidence", usage=None, retrieved=0)
        return
    generate, usage = ai_search.generator(question, owner, ids)
    for kind, value in adaptive_agent.iterate(question, owner, document_ids=ids, generate=generate, research=True,
                                              verifier=ai_search.verifier(owner)):
        if kind == "step":
            yield "status", STAGES[value["step"].split(":")[0]]
    # Fail closed: an answer that cannot be audited is not shown.
    governance.audit(owner, "answer", dict(status=value["status"], documents=len(ids), route=usage["route"],
                                           cited=[c["chunk_id"] for c in value["citations"]], withheld=value["withheld"]))
    yield "result", dict(answer=compose(question, value), sources=sources(value), status=value["status"],
                         usage=usage, retrieved=len(value["evidence"]))
