"""Reads an answer straight from authorized passages, using the deterministic planner.

Everything here stays inside the caller's owner and document scope. The result names a
reason for every part of the question it could not settle; it never holds other text.
"""
import math

from django.db.models import Q
from rest_framework.exceptions import ValidationError

from . import answer_planner, ml_search, query_planner
from .document_scope import apply_document_scope
from .models import KnowledgeChunk

MAX_EXACT = 40       # Passages looked up by an exact product code or name.
MAX_COMPARED = 48    # Phrase pairs compared by meaning for one part of a question.
SOLVED = ("direct", "linked", "contradiction")


def _row(chunk, score):
    return dict(chunk_id=chunk.pk, document_id=chunk.document_id, filename=chunk.document.filename, page=chunk.page,
                chunk_index=chunk.index, text=chunk.text, chunk_metadata=chunk.chunk_metadata, score=score)


class Reader:
    def __init__(self, owner, ids):
        self.owner, self.ids = owner, list(ids)
        self.base = apply_document_scope(KnowledgeChunk.objects.all(), owner, self.ids, *ml_search.config()).select_related("document")
        self.rows = {}

    def add(self, rows):
        """Keep passages from a search, with the table details the search does not return."""
        fresh = {r["chunk_id"]: r for r in rows if r["chunk_id"] not in self.rows}
        for pk, chunk in self.base.in_bulk(list(fresh)).items():
            self.rows[pk] = dict(fresh[pk], **{k: v for k, v in _row(chunk, 0).items() if k != "score"},
                                 score=fresh[pk].get("score", fresh[pk].get("relevance", 0.0)))
        return [self.rows[pk] for pk in (r["chunk_id"] for r in rows) if pk in self.rows]

    def exact(self, need):
        """Every passage that writes an asked code or name, so a second version cannot be missed."""
        wanted = ["-".join(c) for c in need.codes] + need.names
        if not wanted:
            return
        query = Q()
        for name in wanted[:6]:
            query |= Q(text__icontains=name)
        for chunk in self.base.filter(query).order_by("-pk")[:MAX_EXACT]:
            self.rows.setdefault(chunk.pk, _row(chunk, .5))

    def similar(self, pairs):
        """How close the meaning of two short phrases is, for each pair."""
        pairs = pairs[:MAX_COMPARED]
        phrases = list(dict.fromkeys(text for pair in pairs for text in pair))
        try:
            vectors = ml_search.vectors.get_many(self.owner, *ml_search.config(), phrases, ml_search.embed)
        except (ValidationError, ValueError):
            return [0.0] * len(pairs)  # Without a comparison only statements that repeat the wording are accepted.
        unit = {text: [x / (math.hypot(*v) or 1) for x in v] for text, v in zip(phrases, vectors)}
        return [sum(a * b for a, b in zip(unit[x], unit[y])) for x, y in pairs]

    def related(self, text):
        return self.add(ml_search.search(text[:1000], self.owner, document_ids=self.ids)["evidence"])

    def settle(self, target):
        need = answer_planner.understand(target)
        self.exact(need)
        return dict(answer_planner.resolve(need, answer_planner.statements(self.rows.values()), self.similar, self.related),
                    open=answer_planner.is_open(target))

    def settle_each(self, question):
        """One answer per thing when a question asks the same about several."""
        self.exact(answer_planner.understand(question))
        pool = answer_planner.statements(self.rows.values())
        names = answer_planner.subjects(question, pool)
        parts = [query_planner.only(question, name, names) for name in names]
        return [dict(self.settle(p), target=p) for p in parts]


def read(question, targets, owner, ids, rows):
    """Settle every part of a question. Returns the outcome per part and the passages used."""
    reader = Reader(owner, ids)
    reader.add(rows)
    outcomes = [dict(reader.settle(t), target=t) for t in targets]
    if len(targets) > 1 and any(o["status"] not in SOLVED for o in outcomes):
        # Splitting can break a question that is really one chain.
        whole = reader.settle(question)
        if whole["status"] in SOLVED and not answer_planner.subjects(question, answer_planner.statements(reader.rows.values())):
            return [dict(whole, target=question)], reader.rows
    each = reader.settle_each(question)
    if each and all(o["status"] in SOLVED for o in each):
        return each, reader.rows
    return outcomes, reader.rows


def answer(question, owner, ids):
    """Search and read without a language model. Used to inspect the planner on its own."""
    targets = query_planner.plan(question)["queries"]
    rows = [r for t in targets for r in ml_search.search(t, owner, document_ids=ids)["evidence"]]
    outcomes, _ = read(question, targets[1:] or targets, owner, ids, rows)
    numbers, lines = {}, []
    for outcome in outcomes:
        for s in [*outcome.get("through", ()), *outcome["use"], *outcome["older"]]:
            n = numbers.setdefault(s.row["chunk_id"], len(numbers) + 1)
            line = f"{s.text} [{n}]"
            if line not in lines:
                lines.append(line)
    disputed = {s.row["chunk_id"] for o in outcomes if o["status"] == "contradiction" for s in o["use"]}
    return dict(answer="\n".join(lines), reasons=[o["status"] for o in outcomes],
                sources=[dict(document_id=s.row["document_id"], citation_id=numbers[s.row["chunk_id"]], conflict=s.row["chunk_id"] in disputed)
                         for s in {s.row["chunk_id"]: s for o in outcomes for s in [*o.get("through", ()), *o["use"], *o["older"]]}.values()])
