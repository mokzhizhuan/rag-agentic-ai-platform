"""Reads an answer straight from authorized passages, using the deterministic planner.

Everything here stays inside the caller's owner and document scope. The result names a
reason for every part of the question it could not settle; it never holds other text.
"""
import json
import math
import os
from functools import lru_cache
from pathlib import Path

from django.db.models import Q
from rest_framework.exceptions import ValidationError

from core.ai_resources import ResourceError, one_turn
from core.operational_log import emit

from . import answer_planner, evidence_routing, evidence_time, ml_search, query_planner
from .embeddings import embed
from .document_scope import apply_document_scope
from .models import KnowledgeChunk
from .retrieval import RetrievalError

MAX_EXACT = 40       # Passages looked up by an exact product code or name.
MAX_COMPARED = 48    # Phrase pairs compared by meaning for one part of a question.
SOLVED = ("direct", "linked", "contradiction")
CONSIDERED = 5       # Chains the second embedding model puts in order.
ASKED = 5            # Chains a model is asked about for one part of a question.
STARTS = 8
DEEPER = 10          # Passages read when the first search did not settle a question.
SAME_LANGUAGE = .06  # Added to the similarity when choosing what to ask about: statements in another language look closer than they are.
FITTING = .03        # The same for a statement with the asked kind of value.
PROMPT = "Question: {question}\n\nDoes this text answer the question? It may use other words. Reply yes or no.\n\nText: {facts}"
# The compact route asks this first: one instruction for what counts and what does not.
EXACT = ("Decide whether the facts answer the question. Everyday wording counts. A different thing, person, time or condition does not.\n\n"
         "Facts: {facts}\nQuestion: {question}\n\nAnswered (yes or no):")
# Asked about the chosen chain only, when the first reply was not certain. It is stricter about who and what is meant.
STRICT = "Facts:\n{facts}\n\nQuestion: {question}\n\nDo these facts state the answer to exactly this question, about the same thing? Reply yes or no."


@lru_cache
def calibration():
    return json.loads(Path(__file__).with_name("judge_calibration.json").read_text("utf-8"))


def chat_model():
    return os.getenv("OLLAMA_CHAT_MODEL", "llama3.2")


def wide():
    """Whether evidence is looked for past the wording of the question."""
    return reworded() or evidence_routing.enabled()


def calibrated():
    """The weights are only valid for the two models they were measured with."""
    if evidence_routing.enabled():
        return os.getenv("RAG_EVIDENCE_JUDGE", "1") == "1" and evidence_routing.fitted(ml_search.config()[1])
    same = lambda a, b: a.removesuffix(":latest") == b.removesuffix(":latest")
    return (os.getenv("RAG_EVIDENCE_JUDGE", "1") == "1" and same(ml_search.config()[1], calibration()["embedding_model"])
            and same(chat_model(), calibration()["chat_model"]) and not os.getenv("RAG_MODEL_ROUTES", "").strip())


def reworded():
    """Support for questions in other words than the document. Off by default: on the sealed set it refused too little."""
    return os.getenv("RAG_RESEARCH_REWORDED", "0") == "1"


def _odds(probability):
    p = min(max(probability, .001), .999)
    return math.log(p / (1 - p))


def score(probability, similarity, best):
    """The earlier measure: what the model said and how close the meaning is."""
    w = calibration()["earlier"]["weights"]
    return 1 / (1 + math.exp(-(w[0] * _odds(probability) + w[1] * (similarity - .8) + w[2] * (similarity - best) + w[3])))


def features(options, said, n):
    """What tells the chain that answers from the others. ``said`` holds the replies so far, in the order of ``options``."""
    chain, mine = options[n], set(options[n]["facts"])
    others = [i for i, o in enumerate(options) if i != n and not mine & set(o["facts"])]
    return (_odds(said[n]), _odds(said[n]) - max((_odds(said[i]) for i in others if i < len(said)), default=-3.0),
            chain["similarity"] - .8, chain["similarity"] - max((options[i]["similarity"] for i in others), default=.5),
            float(chain["same_language"]), float(chain["fits"]), len(chain["facts"]) - 1, 1.0)


def likely(options, said, n):
    """How likely a chain answers the question."""
    return 1 / (1 + math.exp(-sum(w * f for w, f in zip(calibration()["weights"], features(options, said, n)))))


def described(need, target, options):
    return [dict(similarity=similarity, facts=facts(chain), fits=answer_planner.fits(need, chain[-1]),
                 same_language=answer_planner.script(chain[-1].text) == answer_planner.script(target)) for similarity, chain in options]


def prompt(question, chain, strict=False):
    said, question = facts(chain), evidence_time.timeless(question)
    return STRICT.format(facts="\n".join("- " + f for f in said), question=question) if strict else PROMPT.format(facts=" ".join(said), question=question)


def looks(question, chain):
    """What the judge is asked first, and what when that left a doubt."""
    if evidence_routing.compact():
        return EXACT.format(facts=" ".join(facts(chain)), question=evidence_time.timeless(question)), prompt(question, chain, strict=True)
    return prompt(question, chain, strict=True), prompt(question, chain)


def facts(chain):
    """What the statements say, without the clauses that only date them. Code compares the dates."""
    return list(dict.fromkeys(evidence_time.plain(part) for s in chain for part in s.parts))


def _row(chunk, score):
    return dict(chunk_id=chunk.pk, document_id=chunk.document_id, filename=chunk.document.filename, page=chunk.page,
                chunk_index=chunk.index, text=chunk.text, chunk_metadata=chunk.chunk_metadata, score=score)


class Reader:
    def __init__(self, owner, ids, ask=None):
        """ask(prompt) -> how likely a local model says "yes", or None. Without it only the rules answer."""
        self.owner, self.ids, self.ask = owner, list(ids), ask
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

    def candidates(self, target):
        """Chains of statements that could answer this, closest in meaning first: [(similarity, chain)]."""
        need, target, compact = answer_planner.understand(target), evidence_time.timeless(target), evidence_routing.compact()
        if compact:
            need = answer_planner.everyday(need)
        self.exact(need)
        if wide():  # Without its date words, and deeper: other wording ranks lower. The scope is the same.
            self.add(ml_search.search(target[:1000], self.owner, document_ids=self.ids, top_k=DEEPER * (2 if compact else 1))["evidence"])
        read = lambda rows: answer_planner.statements(rows, loose=True, titles=compact)
        pool = read(self.rows.values())
        words = lambda chain: "\n".join(facts(chain))
        near = dict(zip(map(id, pool), self.similar([(target, words([s])) for s in pool[:MAX_COMPARED]])))
        ranked = sorted((s for s in pool if id(s) in near), key=lambda s: -near[id(s)] - SAME_LANGUAGE * (answer_planner.script(s.text) == answer_planner.script(target)))
        about = [s for s in ranked if answer_planner.is_about(need, s)][:STARTS]
        starts = about + [s for s in ranked if not any(s is a for a in about)][:max(STARTS // 2, STARTS - len(about)) if compact else STARTS // 2]
        found = answer_planner.chains(need, pool, starts, lambda text: read(self.related(text)))
        if wide():
            pool = read(self.rows.values())  # Following a name may have found more.
            found = [c for c in found if not answer_planner.unexplained(need, c, pool)]
        wrong = answer_planner.contradicts if evidence_routing.enabled() else answer_planner.other_day
        found = [c for c in found if not wrong(need, c)]
        order = lambda pair: -pair[0] - SAME_LANGUAGE * (answer_planner.script(pair[1][-1].text) == answer_planner.script(target)) - FITTING * answer_planner.fits(need, pair[1][-1])
        return need, sorted(zip(self.similar([(target, words(c)) for c in found]), found), key=order)

    def related(self, text):
        return self.add(ml_search.search(text[:1000], self.owner, document_ids=self.ids)["evidence"])

    def settle(self, target):
        need = answer_planner.understand(target)
        self.exact(need)
        found = answer_planner.resolve(need, answer_planner.statements(self.rows.values()), self.similar, self.related)
        is_open = answer_planner.is_open(target)
        if self.ask and not found.get("sure") and (wide() or not is_open) and found["status"] != "uncertain":
            found = self.judge(target, found)
        return dict(found, open=is_open and found["status"] != "unchecked")

    def judge(self, target, found):
        """Let the model say which chain of source statements answers the question. It writes nothing itself."""
        if evidence_routing.compact():
            try:
                with one_turn():
                    return self.route(target, *self.candidates(target), found)
            except ResourceError as error:
                raise RetrievalError("The local model is busy.") from error
        need, options = self.candidates(target)
        if evidence_routing.enabled():
            return self.route(target, need, options, found)
        if reworded():
            return self.choose(target, need, options, found)
        return self.choose_earlier(target, need, options, found)

    def choose(self, target, need, options, found):
        limits, replies, best, value = calibration(), [], None, 0.0
        shown = described(need, target, options[:ASKED])
        for _, chain in options[:ASKED]:
            said = self.ask(prompt(target, chain))
            if said is None:
                return found  # No judge right now: keep what the rules found.
            replies.append(said)
            value, best = max((likely(shown, replies, n), -n) for n in range(len(replies)))
            if value >= limits["enough"] or len(replies) >= 2 and max(replies) < limits["hopeless"]:
                break  # Clear enough, or the closest statements are not even about it.
        if best is not None and value >= limits["threshold"] and replies[-best] >= limits["least"]:
            chain, said = options[-best][1], replies[-best]
            strict = self.ask(prompt(target, chain, strict=True)) if said < limits["certain"] else 1.0
            if strict is None:
                return found
            if strict >= limits["strict"]:
                return dict(answer_planner.newest(need, chain, [c for _, c in options]), judged=True)
        return self.unsettled(found)

    def closest(self, question, texts):
        """How close each text is to the question for the second embedding model. An outage is an error, not a zero."""
        model = evidence_routing.policy()["ranker_model"]
        try:
            asked, *given = ml_search.vectors.get_many(self.owner, "ollama", model, [question, *texts], lambda missing: embed(missing, model))
        except (ValidationError, ValueError) as error:
            raise RetrievalError("The evidence could not be compared.") from error
        return [sum(a * b for a, b in zip(asked, v)) / ((math.hypot(*asked) * math.hypot(*v)) or 1) for v in given]

    def compare(self, question, options):
        """Fill in "close": from the second embedding model, or the similarity that is already known when there is none."""
        ranked = options and evidence_routing.policy()["ranker_model"]
        closest = self.closest(question, [" ".join(o["facts"]) for o in options]) if ranked else [o["similarity"] for o in options]
        for one, close in zip(options, closest):
            one["close"] = close

    def route(self, target, need, options, found):
        """Check as much as this question needs, within a fixed number of model calls."""
        question, shown = evidence_time.timeless(target), described(need, target, options[:CONSIDERED])

        put = lambda n, again: self.ask(looks(target, options[n][1])[again])
        best, route, asked = evidence_routing.choose(shown, lambda n: put(n, 0), lambda n: put(n, 1), lambda options: self.compare(question, options))
        emit("ai.route", reason=route, count=asked, model=evidence_routing.policy()["judge_model"])
        if best is not None:
            # Two versions differ in their dates, also when a month is written as a word.
            undated = lambda s: evidence_time.plain(s.own)
            chain = options[best][1]  # A version nobody was asked about still counts.
            versions = [[*chain[:-1], s] for s in answer_planner.statements(self.rows.values(), loose=True) if s.text != chain[-1].text]
            return dict(answer_planner.newest(need, chain, versions, undated), judged=True, route=route)
        if route == "unchecked":
            return dict(use=[], older=[], status="unchecked", judged=True, route=route)
        return dict(self.unsettled(found), route=route)

    def unsettled(self, found):
        status = found["status"] if found["status"] not in SOLVED else "broken_link" if found["status"] == "linked" else "attribute_missing"
        return dict(use=[], older=[], status=status, judged=True, choices=found.get("choices", []))

    def choose_earlier(self, target, need, options, found):
        limits = calibration()["earlier"]
        options = sorted((o for o in options if answer_planner.fits(need, o[1][-1])), key=lambda o: -o[0])
        ask = lambda chain: self.ask(prompt(target, chain, strict=True))
        best, threshold, judged = options[0][0] if options else 0.0, limits["threshold"], []
        for similarity, chain in options[:4]:
            if score(.97, similarity, best) < threshold:
                break  # Too far from the question for any reply to change the outcome.
            said = ask(chain)
            if said is None:
                return found
            judged.append((score(said, similarity, best), chain))
            if judged[-1][0] >= limits["enough"]:
                break
        value, chain = max(judged, key=lambda j: j[0], default=(0.0, None))
        # A longer chain that is hardly better only adds what was not asked.
        value, chain = next(((v, c) for v, c in sorted(judged, key=lambda j: len(j[1])) if v >= max(threshold, value - .1)), (value, chain))
        if value >= threshold:
            return dict(answer_planner.newest(need, chain, [c for _, c in options]), judged=True)
        return self.unsettled(found)

    def settle_each(self, question):
        """One answer per thing when a question asks the same about several."""
        self.exact(answer_planner.understand(question))
        pool = answer_planner.statements(self.rows.values())
        names = answer_planner.subjects(question, pool)
        parts = [query_planner.only(question, name, names) for name in names]
        return [dict(self.settle(p), target=p) for p in parts]


def read(question, targets, owner, ids, rows, ask=None):
    """Settle every part of a question. Returns the outcome per part and the passages used."""
    reader = Reader(owner, ids, ask)
    reader.add(rows)
    names = answer_planner.subjects(question, answer_planner.statements(reader.rows.values()))
    if len(names) > 1 and answer_planner.listed(question, names):
        targets = [query_planner.only(question, name, names) for name in names]  # The same asked about several things.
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


def answer(question, owner, ids, ask=None):
    """Search and read without a language model. Used to inspect the planner on its own."""
    targets = query_planner.plan(question)["queries"]
    rows = [r for t in targets for r in ml_search.search(t, owner, document_ids=ids)["evidence"]]
    outcomes, _ = read(question, targets[1:] or targets, owner, ids, rows, ask)
    numbers, lines = {}, []
    for outcome in outcomes:
        for s in [*outcome.get("through", ()), *outcome["use"], *outcome["older"]]:
            n = numbers.setdefault(s.row["chunk_id"], len(numbers) + 1)
            for part in s.parts:
                if (line := f"{part} [{n}]") not in lines:
                    lines.append(line)
    disputed = {s.row["chunk_id"] for o in outcomes if o["status"] == "contradiction" for s in o["use"]}
    return dict(answer="\n".join(lines), reasons=[o["status"] for o in outcomes],
                sources=[dict(document_id=s.row["document_id"], citation_id=numbers[s.row["chunk_id"]], conflict=s.row["chunk_id"] in disputed)
                         for s in {s.row["chunk_id"]: s for o in outcomes for s in [*o.get("through", ()), *o["use"], *o["older"]]}.values()])
