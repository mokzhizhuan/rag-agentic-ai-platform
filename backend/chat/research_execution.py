"""Background research with four bounded roles that share one evidence registry.

planner -> retriever -> writer -> verifier. All of them only read, always as
the run's owner. Progress is saved after each search step, so a stopped run
can continue. A model request that may already have run is never sent again:
the run then finishes with checked excerpts.
"""
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

from django.db import transaction

from knowledge import adaptive_agent, ai_search, governance, research_chat

from .durable_models import AgentRun

ROLES = dict(plan="planner", read="verifier", retrieve="retriever", grade="verifier", compare="verifier", generate="writer", verify="verifier")
COUNTS = ("found", "queries", "conflicts", "attempt", "sufficient", "available", "elapsed_ms")
SOURCE_FIELDS = ("document_id", "chunk_index", "page", "filename", "similarity", "citation_id", "conflict", "path")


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
    owner, question, cancelled, calls = run.owner_sub, run.objective, _Cancelled(run_id), [0]
    ids = research_chat.documents(owner)
    saved = run.checkpoint
    # Continuing by hand allows a new model request; recovery after a crash does not.
    round_number = run.events.filter(payload__status="resumed").count()
    if saved:  # Never widen: only documents the run started with that are still available.
        ids = [i for i in saved["document_ids"] if i in set(ids)]

    def request():
        calls[0] += 1
        return uuid5(NAMESPACE_URL, f"research:{run_id}:{round_number}:{calls[0]}")

    def record(action):
        with transaction.atomic():
            current = AgentRun.objects.select_for_update().get(pk=run_id)
            if current.status != "running" or (current.owner_sub, current.objective) != (owner, question):
                raise ValueError("Run changed.")
            action(current)

    if not ids:
        text = research_chat.nothing_found(question)
        return record(lambda r: finish(r, "completed", state=dict(answer=text, sources=[], retrieved=0)))
    generate, usage = ai_search.generator(question, owner, ids, request=request, cancelled=cancelled)
    result = None
    for kind, value in adaptive_agent.iterate(
            question, owner, document_ids=ids, generate=generate, cancelled=cancelled, research=True, checkpoints=True,
            verifier=ai_search.verifier(owner), resume=saved.get("state")):
        if kind == "step":
            role = ROLES[value["step"].split(":")[0]]
            event = dict(node="research_" + role, status="completed", **{k: value[k] for k in COUNTS if k in value})
            record(lambda r: append_event(r, event))
        elif kind == "checkpoint":
            def save(r):
                r.checkpoint = dict(document_ids=ids, state=value)
                r.save(update_fields=["checkpoint", "updated_at"])
            record(save)
        else:
            result = value
    if result["status"] in ("cancelled", "timeout", "withdrawn"):
        status, code = dict(cancelled=("cancelled", ""), timeout=("interrupted", "time_limit"),
                            withdrawn=("failed", "retrieval_evidence_changed"))[result["status"]]
        return record(lambda r: finish(r, status, code))
    # Fail closed: a result that cannot be audited is not saved.
    governance.audit(owner, "answer", dict(status=result["status"], documents=len(ids), route=usage["route"],
                                           cited=[c["chunk_id"] for c in result["citations"]], withheld=result["withheld"]))
    outcome = dict(answer=research_chat.compose(question, result), retrieved=len(result["evidence"]),
                   sources=[{k: s[k] for k in SOURCE_FIELDS} for s in research_chat.sources(result)])

    def publish(r):
        if r.cancel_requested:  # A cancellation accepted before the result is saved wins.
            finish(r, "cancelled")
        else:
            finish(r, "completed", state=outcome)
    record(publish)
