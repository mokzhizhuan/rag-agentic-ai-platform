"""Background research with four bounded roles that share one evidence registry.

planner -> retriever -> writer -> verifier. All of them only read, always as
the run's owner. Progress is saved after each search step, so a stopped run
can continue. Text that a model may already have written is never asked for
again: the run then finishes with checked excerpts. When search or the model
is away, the run waits and tries again a few times.
"""
from datetime import timedelta
from hashlib import sha256
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

import requests
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from knowledge import adaptive_agent, ai_observability, ai_search, governance, model_router, research_chat
from knowledge.retrieval import RetrievalError

from .durable_models import AgentRun

ROLES = dict(plan="planner", read="verifier", retrieve="retriever", grade="verifier", compare="verifier", generate="writer", verify="verifier")
COUNTS = ("found", "queries", "conflicts", "attempt", "sufficient", "available", "elapsed_ms")
WAITS = (30, 120, 600)      # Seconds before a run tries again when search or the model was away.
SOURCE_FIELDS = ("document_id", "chunk_index", "page", "filename", "similarity", "citation_id", "conflict", "path", "chunk_id", "retrieval_profile")


class ServiceAway(Exception):
    """The local model did not answer; the run is put back instead of finishing without it."""


AWAY = (ServiceAway, RetrievalError, ValidationError, requests.RequestException, TimeoutError)


def postpone(run, tries):
    from .durable_execution import append_event
    run.status, run.lease, run.retry_at = "queued", None, timezone.now() + timedelta(seconds=WAITS[tries])
    run.save(update_fields=["status", "lease", "retry_at", "updated_at"])
    append_event(run, dict(status="retrying", after_seconds=WAITS[tries]))


class _Cancelled:
    """Ask the database at most twice a second; model streams check far more often."""
    def __init__(self, run_id):
        self.run_id, self.checked, self.value = run_id, 0, False

    def __call__(self):
        if not self.value and monotonic() - self.checked > .5:
            self.checked = monotonic()
            self.value = not AgentRun.objects.filter(pk=self.run_id, status="running", cancel_requested=False).exists()
        return self.value


def drive_research(run_id):
    from .durable_execution import append_event, finish
    run = AgentRun.objects.get(pk=run_id)
    owner, question, lease, cancelled, calls = run.owner_sub, run.objective, run.lease, _Cancelled(run_id), [0]
    ids = research_chat.documents(owner)
    saved = run.checkpoint
    # Continuing by hand allows a new model request; recovery after a crash does not.
    round_number = run.events.filter(payload__status="resumed").count()
    recoveries, tries = (run.events.filter(payload__status=s).count() for s in ("recovered", "retrying"))
    judged = dict(saved.get("judged", {}))   # What the model already said about evidence, by the hash of the question put to it.
    if saved:  # Never widen: only documents the run started with that are still available.
        ids = [i for i in saved["document_ids"] if i in set(ids)]

    def request():
        calls[0] += 1
        return uuid5(NAMESPACE_URL, f"research:{run_id}:{round_number}:{calls[0]}")

    def record(action):
        with transaction.atomic():
            current = AgentRun.objects.select_for_update().get(pk=run_id)
            if current.status != "running" or current.lease != lease or (current.owner_sub, current.objective) != (owner, question):
                raise ValueError("Run changed.")
            action(current)

    if not ids:
        text = research_chat.nothing_found(question)
        return record(lambda r: finish(r, "completed", state=dict(answer=text, sources=[], retrieved=0)))
    state, asking = saved.get("state"), [None]
    write, usage = ai_search.generator(question, owner, ids, request=lambda: asking[0] or request(), cancelled=cancelled)

    def save(r):
        r.checkpoint = dict(document_ids=ids, state=state, judged=judged)
        r.save(update_fields=["checkpoint", "updated_at"])

    def generate(prompt, scored=False):
        """Judging evidence is free and changes nothing, so after a crash it may be asked again. Writing may not."""
        if not scored:
            return write(prompt)
        key = sha256(prompt.encode()).hexdigest()
        if key not in judged:
            asking[0] = uuid5(NAMESPACE_URL, f"judge:{run_id}:{round_number}:{recoveries}:{tries}:{key}")
            try:
                judged[key] = write(prompt, True)
            except (model_router.BudgetExceeded, model_router.Cancelled):
                raise
            except (RuntimeError, TimeoutError):
                if tries < len(WAITS):
                    raise ServiceAway from None  # Wait for the model instead of refusing because nobody could judge.
                raise
            finally:
                asking[0] = None
            record(save)
        return judged[key]
    generate.scores = True
    result = None
    try:
        for kind, value in adaptive_agent.iterate(
                question, owner, document_ids=ids, generate=generate, cancelled=cancelled, research=True, checkpoints=True,
                verifier=ai_search.verifier(owner), resume=state):
            if kind == "step":
                role = ROLES[value["step"].split(":")[0]]
                event = dict(node="research_" + role, status="completed", **{k: value[k] for k in COUNTS if k in value})
                record(lambda r: append_event(r, event))
            elif kind == "checkpoint":
                state = value
                record(save)
            else:
                result = value
    except AWAY:
        if tries >= len(WAITS):
            raise
        return record(lambda r: postpone(r, tries))
    if result["status"] in ("cancelled", "timeout", "withdrawn"):
        status, code = dict(cancelled=("cancelled", ""), timeout=("interrupted", "time_limit"),
                            withdrawn=("failed", "retrieval_evidence_changed"))[result["status"]]
        return record(lambda r: finish(r, status, code))
    # Fail closed: a result that cannot be audited is not saved.
    governance.audit(owner, "answer", dict(status=result["status"], documents=len(ids), route=usage["route"],
                                           cited=[c["chunk_id"] for c in result["citations"]], withheld=result["withheld"]))
    ai_observability.record(owner, question, dict(result, mode="background", model=usage), result["timings"]["total"])
    outcome = dict(answer=research_chat.compose(question, result), retrieved=len(result["evidence"]),
                   sources=[{k: s[k] for k in SOURCE_FIELDS} for s in research_chat.sources(result)])

    def publish(r):
        if r.cancel_requested:  # A cancellation accepted before the result is saved wins.
            finish(r, "cancelled")
        else:
            finish(r, "completed", state=outcome)
    record(publish)
