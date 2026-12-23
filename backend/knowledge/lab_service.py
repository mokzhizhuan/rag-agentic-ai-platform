import json
from functools import lru_cache
from time import monotonic

from .benchmark_suite import offline, report
from .evaluation_dashboard import MODES, aggregate


@lru_cache(maxsize=2)
def synthetic(k):
    rows = json.loads(report(offline, "synthetic"))["details"]
    return {lang: {mode: aggregate([r for r in rows if lang == "all" or
                                     r["language"] == lang], mode, k)
                   for mode in MODES} for lang in ("all", "en", "zh", "ja", "ko")}


def evaluate(data, owner):
    if not isinstance(data, dict) or not isinstance(owner, str) or not owner.strip():
        raise ValueError
    k = data.get("k")
    if set(data) == {"k"} and type(k) is int and k in (1, 2):
        return {"metrics": synthetic(k)}
    if set(data) != {"question", "ids"}:
        raise ValueError
    ids, q = data["ids"], data["question"]
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 8 or
            any(type(i) is not int or not 0 < i < 2**63 for i in ids)
            or len(set(ids)) != len(ids) or not isinstance(q, str)
            or not 2 <= len(q.strip()) <= 1000):
        raise ValueError
    return live(q.strip(), owner, ids)


def live(question, owner, ids):
    from .embeddings import config
    from .research_agent import run
    if config()[0] != "ollama":
        raise ValueError
    start = monotonic()
    packet = run(question, owner, document_ids=ids)
    if packet["status"] not in ("complete", "no_evidence"):
        raise RuntimeError("Research interrupted")
    result = packet["result"]
    return {"evidence": result["evidence"], "links": result["links"],
            "trace": packet["trace"], "ms": round((monotonic()-start)*1000)}
