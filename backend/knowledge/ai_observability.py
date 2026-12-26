"""Content-free run history for AI search. Questions and answers are not stored."""
import logging
import math
from collections import Counter
from datetime import timedelta

from django.db import DatabaseError, transaction
from django.utils import timezone

from core.operational_log import emit

from .models import AiRun, ModelUsage
from .query_profile import profile

log = logging.getLogger(__name__)
MAX_ROWS = 5000
UNFINISHED = ("error", "timeout", "cancelled", "withdrawn")  # Counted, but kept out of the times of finished runs.


def _save(owner, question, **fields):
    try:
        details = profile(question)
        with transaction.atomic():
            AiRun.objects.create(owner_sub=owner, language=details["language"], kind=details["kind"], **fields)
        emit("ai.run", result=fields["status"], duration_ms=round(fields["elapsed_ms"], 2), reason=fields.get("reason"),
             queue_ms=fields.get("stages", {}).get("queue"))
    except (DatabaseError, ValueError) as exc:  # Telemetry must never fail a search.
        log.warning("AI run was not recorded: %s", type(exc).__name__)


def record(owner, question, result, elapsed_ms):
    _save(owner, question, mode=result["mode"], elapsed_ms=elapsed_ms,
          status=result.get("status") or ("evidence" if result["evidence"] else "no_evidence"),
          confidence=result.get("confidence", 0.0), evidence_count=len(result["evidence"]),
          rounds=result.get("rounds", 1), stages=result.get("timings", {}),
          route=(result.get("model") or {}).get("route") or "",
          reason=next((r["reason"] for r in result.get("reasons") or ()), ""))


def record_stopped(owner, mode, question, status, elapsed_ms, step=""):
    _save(owner, question, mode=mode, status=status, elapsed_ms=elapsed_ms, reason=step)


def record_failure(owner, mode, question, elapsed_ms):
    record_stopped(owner, mode, question, "error", elapsed_ms)


def _percentile(values, share):
    return round(sorted(values)[math.ceil(share * len(values)) - 1], 2)


def summarize(owner, days=7):
    since = timezone.now() - timedelta(days=days)
    runs = list(AiRun.objects.filter(owner_sub=owner, created_at__gte=since).order_by("-created_at")[:MAX_ROWS])
    modes = {}
    for mode in sorted({r.mode for r in runs}):
        rows = [r for r in runs if r.mode == mode]
        good = [r for r in rows if r.status not in UNFINISHED] or rows
        stages = {name: [r.stages[name] for r in rows if name in r.stages]
                  for name in sorted({n for r in rows for n in r.stages})}
        modes[mode] = dict(
            runs=len(rows), timed_runs=len(good), p50_ms=_percentile([r.elapsed_ms for r in good], .5),
            p95_ms=_percentile([r.elapsed_ms for r in good], .95),
            mean_confidence=round(sum(r.confidence for r in rows) / len(rows), 3),
            statuses=dict(Counter(r.status for r in rows)), by_language=dict(Counter(r.language for r in rows)),
            reasons=dict(Counter(r.reason for r in rows if r.reason and r.status not in UNFINISHED)),
            stopped_after=dict(Counter(r.reason or "start" for r in rows if r.status in UNFINISHED)),
            stage_p95_ms={name: _percentile(values, .95) for name, values in stages.items()},
            stages={name: dict(p50_ms=_percentile(values, .5), p95_ms=_percentile(values, .95), n=len(values)) for name, values in stages.items()})
    fields = ("day", "route", "calls", "failures", "input_tokens", "output_tokens", "cost_micros",
              "uncertain_tokens", "uncertain_micros")
    usage = list(ModelUsage.objects.filter(owner_sub=owner, day__gte=since.date()).order_by("-day", "route").values(*fields))
    return dict(days=days, modes=modes, usage=usage, truncated=len(runs) == MAX_ROWS)


def purge(days):
    return AiRun.objects.filter(created_at__lt=timezone.now() - timedelta(days=days)).delete()[0]
