"""Research answers for the assistant. Progress is streamed; draft text never is."""
import os
from time import perf_counter

from . import adaptive_agent, ai_observability, ai_search, document_layout, governance
from .embeddings import config
from .grounding import ABSTENTION
from .models import KnowledgeDocument
from .query_profile import language
from .retrieval import RetrievalError

MAX_DOCUMENTS = 200
STAGES = dict(read="Checking citations...", plan="Planning the search...", retrieve="Searching your documents...", grade="Checking the evidence...",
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
# Why there is no answer, in the words of the question's language.
_REASONS = {
    "en": dict(subject_missing="Your documents do not mention what you asked about.", attribute_missing="Your documents mention it, but do not state this.",
               broken_link="One step is documented, but the document that completes it is missing.", ambiguous="More than one match is possible. Name the one you mean.",
               uncertain="A scanned value could not be read reliably. Check the original page.",
               not_current="Your documents state this only for another time. Ask about a specific date to see it.",
               unchecked="The local model did not answer, so the documents could not be checked. This does not mean the answer is missing. Try again."),
    "zh": dict(subject_missing="您的文档中没有提到所问的对象。", attribute_missing="您的文档提到了它，但没有说明这一点。",
               broken_link="文档说明了其中一步，但缺少能够接上的内容。", ambiguous="有多个可能的对象，请说明您指的是哪一个。", uncertain="扫描件中的数值无法可靠识别，请查看原页面。",
               not_current="您的文档只说明了其他时间的情况。可以询问具体日期来查看。",
               unchecked="本地模型没有响应，因此无法核对文档。这并不表示文档中没有答案，请重试。"),
    "ja": dict(subject_missing="文書には、お尋ねの対象が出てきません。", attribute_missing="文書に対象は出てきますが、この点は書かれていません。",
               broken_link="途中までは確認できましたが、続きを示す文書がありません。", ambiguous="該当するものが複数あります。どれのことか指定してください。", uncertain="スキャンされた値を確実に読み取れませんでした。元のページを確認してください。",
               not_current="文書には、別の時期についてだけ書かれています。日付を指定して質問すると確認できます。",
               unchecked="ローカルモデルが応答しなかったため、文書を確認できませんでした。答えがないという意味ではありません。もう一度お試しください。"),
    "ko": dict(subject_missing="문서에 질문하신 대상이 나오지 않습니다.", attribute_missing="문서에 대상은 나오지만 이 내용은 적혀 있지 않습니다.",
               broken_link="한 단계는 확인했지만 다음 단계를 보여 주는 문서가 없습니다.", ambiguous="해당하는 대상이 여러 개입니다. 어느 것인지 알려 주세요.", uncertain="스캔한 값을 확실하게 읽지 못했습니다. 원본 페이지를 확인하세요.",
               not_current="문서에는 다른 시기의 내용만 적혀 있습니다. 날짜를 지정해 질문하면 볼 수 있습니다.",
               unchecked="로컬 모델이 응답하지 않아 문서를 확인하지 못했습니다. 답이 없다는 뜻은 아닙니다. 다시 시도해 주세요."),
}
UNCHECKED = tuple(r["unchecked"] for r in _REASONS.values())
_OLDER = {"en": "Replaced by a newer version:", "zh": "已被新版本取代：", "ja": "新しい版に置き換えられた内容：", "ko": "새 버전으로 대체된 내용:"}


def enabled():
    return os.getenv("RAG_RESEARCH_MODE", "1") == "1"


def compose(question, result):
    """The message shown to the user: verified lines plus fixed wording in the question's language."""
    nothing, disagree, dates, missing = _TEXT[language(question)]
    why = [_REASONS[language(question)][r] for r in dict.fromkeys(r["reason"] for r in result.get("reasons", ())) if r in _REASONS["en"]]
    choices = list(dict.fromkeys(c for r in result.get("reasons", ()) for c in r.get("choices", ())))
    if result["answer"] in (None, "", ABSTENTION) and any(r["reason"] == "unchecked" for r in result.get("reasons", ())):
        return _REASONS[language(question)]["unchecked"]  # An outage says nothing about the documents.
    if result["answer"] in (None, "", ABSTENTION):
        return "\n".join([nothing, *why, *(f"- {c}" for c in choices)])
    older = result.get("older", [])
    lines = [line for line in result["answer"].split("\n") if line not in older]
    if older:
        lines += [_OLDER[language(question)], *older]
    if result["conflicts"]:
        lines.insert(0, disagree)
        years = sorted({y for c in result["conflicts"] for y in c["years"]})
        if years:
            lines.append(f"{dates} {', '.join(years)}")
    if result["unanswered"] and len(result["questions"]) > 1 and result["status"] != "excerpt":
        lines.append(f"{missing} {'; '.join(result['unanswered'])}")
    return "\n".join(lines)


def _excerpt(row):
    """A table row is shown with its column names, not as it is stored."""
    source = (row.get("chunk_metadata") or {}).get("source") or {}
    if source.get("headers") and source.get("cells"):
        return document_layout.row_text(source["headers"], source["cells"])
    return row["text"][:2000]


def sources(result):
    """Only passages the answer cites, with the path that led to each one."""
    rows = {r["chunk_id"]: r for r in result["evidence"]}
    disputed = {s["chunk_id"] for c in result["conflicts"] for s in c["statements"]}
    names = {pk: r["filename"] for pk, r in rows.items()}
    return [dict(document_id=rows[c["chunk_id"]]["document_id"], filename=c["filename"], page=c["page"],
                 chunk_index=rows[c["chunk_id"]]["chunk_index"], chunk_id=c["chunk_id"], citation_id=c["citation_id"],
                 excerpt=_excerpt(rows[c["chunk_id"]]), similarity=None,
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
    began, first, step = perf_counter(), None, ""
    elapsed = lambda: (perf_counter() - began) * 1000
    ids = documents(owner)
    if not ids:
        yield "result", dict(answer=nothing_found(question), sources=[], status="no_evidence", usage=None, retrieved=0)
        return
    generate, usage = ai_search.generator(question, owner, ids)
    try:
        for kind, value in adaptive_agent.iterate(question, owner, document_ids=ids, generate=generate, research=True,
                                                  verifier=ai_search.verifier(owner)):
            if kind == "step":
                first, step = first or elapsed(), value["step"].split(":")[0]
                yield "status", STAGES[value["step"].split(":")[0]]
    except GeneratorExit:  # The browser went away; nothing more is computed.
        ai_observability.record_stopped(owner, "assistant", question, "cancelled", elapsed(), step)
        raise
    except Exception:
        ai_observability.record_stopped(owner, "assistant", question, "error", elapsed(), step)
        raise
    # Fail closed: an answer that cannot be audited is not shown.
    governance.audit(owner, "answer", dict(status=value["status"], documents=len(ids), route=usage["route"],
                                           cited=[c["chunk_id"] for c in value["citations"]], withheld=value["withheld"]))
    times = dict(value["timings"], first_progress=round(first or 0, 2), first_answer=round(elapsed(), 2))
    ai_observability.record(owner, question, dict(value, mode="assistant", timings=times, model=usage), elapsed())
    yield "result", dict(answer=compose(question, value), sources=sources(value), status=value["status"],
                         usage=usage, retrieved=len(value["evidence"]))
