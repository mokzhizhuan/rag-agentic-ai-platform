"""Validated entry point for the AI search endpoint."""
from . import adaptive_agent, graph_store, ml_search
from .embeddings import config

MODES = ("ml", "graph", "agent")
EVIDENCE = ("chunk_id", "document_id", "filename", "page", "chunk_index", "hop", "path", "clauses")


def normalize(data):
    if not isinstance(data, dict) or set(data) != {"question", "ids", "mode"}:
        raise ValueError("Invalid request")
    question, ids, mode = data["question"], data["ids"], data["mode"]
    if (mode not in MODES or not isinstance(question, str) or not 2 <= len(question.strip()) <= 1000
            or not isinstance(ids, list) or not 1 <= len(ids) <= 20
            or any(type(i) is not int or not 0 < i < 2**63 for i in ids) or len(set(ids)) != len(ids)):
        raise ValueError("Invalid request")
    return question.strip(), ids, mode


def public(rows):
    return [dict({k: r[k] for k in EVIDENCE if k in r}, excerpt=r["text"][:1200],
                 score=round(r.get("score", r.get("relevance", 0)), 4)) for r in rows]


def run(data, owner):
    question, ids, mode = normalize(data)
    if config()[0] != "ollama":
        raise ValueError("Local embeddings required")
    engine = {"ml": ml_search.search, "graph": graph_store.retrieve, "agent": adaptive_agent.run}[mode]
    result = engine(question, owner, document_ids=ids)
    keep = ("confidence", "links", "timings", "lexical", "reranker", "reranker_source", "questions", "uncovered",
            "status", "answer", "citations", "rounds", "trace")
    return dict({k: result[k] for k in keep if k in result}, mode=mode, evidence=public(result["evidence"]))
