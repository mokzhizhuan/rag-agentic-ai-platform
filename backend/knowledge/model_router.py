"""Route generation to the cheapest capable model within a persistent daily budget.

Token reservations are taken before each call under a row lock, so parallel
workers cannot overspend together. Every attempt has its own ledger row, so a
repeated request, a lost worker or an unclear failure cannot charge twice or
return tokens that may have been used. Prompts and answers are never stored.
Costs are integers in millionths of a dollar; local models cost nothing.
"""
import json
import math
import os
import random
import re
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from functools import lru_cache
from time import monotonic, sleep
from uuid import UUID, uuid4

from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from core.operational_log import emit

from . import evidence_routing
from .governance import personal_data
from .query_profile import profile
from .route_health import LocalHealth, default_health, route_key, token

ATTEMPTS = 2            # Per route.
DEADLINE = 90           # Seconds for one answer, including retries and other routes.
GRACE = 60              # A reservation this long past its deadline belongs to a lost worker.
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,59}")


class BudgetExceeded(RuntimeError):
    """The owner's daily allowance does not cover any capable route."""


class DuplicateRequest(RuntimeError):
    """This request ID was already accepted; it is never sent to a model again."""


class Cancelled(RuntimeError):
    """The caller stopped waiting."""


class ProviderRejected(TimeoutError):
    """The provider certainly did not run the request, so nothing is owed."""
    def __init__(self, message, *, reason="rejected", retry_after=0):
        super().__init__(message)
        self.reason, self.retry_after = reason, retry_after


class Call:
    """Limits and timing for the call in progress. Providers read it with current_call()."""
    def __init__(self, deadline, cancelled, scored=False):
        self.deadline, self.cancelled, self.first_token_ms, self._start = deadline, cancelled, None, monotonic()
        self.scored, self.probability = scored, None  # For yes/no questions: how likely the model found "yes".

    def remaining(self):
        return self.deadline - monotonic()

    def check(self):
        if self.cancelled():
            raise Cancelled("Cancelled")
        if self.remaining() <= 0:
            raise TimeoutError("Deadline reached")

    def first_token(self):
        if self.first_token_ms is None:
            self.first_token_ms = round((monotonic() - self._start) * 1000, 2)


_call = ContextVar("model_call", default=None)


def current_call():
    return _call.get()


@dataclass(frozen=True)
class Route:
    """tier: 1 small, 2 medium, 3 large. Costs are dollars per million tokens."""
    name: str
    model: str
    tier: int
    input_cost: Decimal = Decimal(0)
    output_cost: Decimal = Decimal(0)
    endpoint: str = "local"

    @property
    def paid(self):
        return bool(self.input_cost or self.output_cost)

    def cost(self, incoming, outgoing):
        value = self.input_cost * incoming + self.output_cost * outgoing
        return int(value.to_integral_value(rounding=ROUND_CEILING))


def load_routes():
    """Read RAG_MODEL_ROUTES, or use the configured local chat model alone."""
    text = os.getenv("RAG_MODEL_ROUTES", "").strip()
    if not text:
        return [Route("local", os.getenv("OLLAMA_CHAT_MODEL", "llama3.2"), 1)]
    try:
        rows = json.loads(text)
        routes = [Route(r["name"], r["model"], r["tier"], Decimal(str(r.get("input_cost", 0))),
                        Decimal(str(r.get("output_cost", 0))), r.get("endpoint", "local")) for r in rows
                  if not set(r) - {"name", "model", "tier", "input_cost", "output_cost", "endpoint"}]
        valid = (isinstance(rows, list) and 1 <= len(rows) <= 8 and len(routes) == len(rows)
                 and len({r.name for r in routes}) == len(routes)
                 and all(isinstance(v, str) and NAME.fullmatch(v) for r in routes for v in (r.name, r.model))
                 and all(type(r.tier) is int and 1 <= r.tier <= 3 for r in routes)
                 # A rented GPU must declare a price, so it stays off without a cost budget.
                 and all(r.endpoint == "local" or (r.endpoint == "cloud" and r.paid) for r in routes)
                 and all(c.is_finite() and 0 <= c <= 1000 for r in routes for c in (r.input_cost, r.output_cost)))
    except (ValueError, KeyError, TypeError, AttributeError, InvalidOperation):
        valid = False
    if not valid:
        raise ValueError("Invalid RAG_MODEL_ROUTES")
    return routes


def difficulty(question, evidence_count):
    kind = profile(question)["kind"]
    if kind in ("compare", "broad"):
        return 3
    return 2 if kind == "multi" or evidence_count > 4 else 1


def eligible(routes, level):
    """Capable routes first, cheapest then smallest; weaker routes only as fallback."""
    return sorted(routes, key=lambda r: (r.tier < level, r.input_cost + r.output_cost,
                                         r.tier if r.tier >= level else -r.tier, r.name))


def _lock(owner):
    with connection.cursor() as cursor:  # One ledger change at a time per owner.
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ["model-usage:" + owner])


def _close(row, status, *, reason="", usage=None, call=None):
    """Move one reservation to its final state exactly once. The owner lock must be held."""
    from .models import ModelReservation, ModelUsage
    row = ModelReservation.objects.select_for_update().get(pk=row.pk)
    if row.status != "reserved" and not (row.status == "uncertain" and status in ("settled", "released")):
        return False
    total = ModelUsage.objects.select_for_update().get(pk=row.usage_id)
    held = "reserved" if row.status == "reserved" else "uncertain"
    setattr(total, f"{held}_tokens", getattr(total, f"{held}_tokens") - row.tokens)
    setattr(total, f"{held}_micros", getattr(total, f"{held}_micros") - row.micros)
    if row.status == "reserved":
        total.calls += 1
        total.failures += status != "settled" or bool(reason)
    if status == "uncertain":
        total.uncertain_tokens += row.tokens
        total.uncertain_micros += row.micros
    if usage:
        row.input_tokens, row.output_tokens, row.cost_micros = usage
        total.input_tokens += usage[0]
        total.output_tokens += usage[1]
        total.cost_micros += usage[2]
    row.status, row.reason = status, reason[:20]
    if call:
        row.first_token_ms = call.first_token_ms
        row.elapsed_ms = round((monotonic() - call._start) * 1000, 2)
    row.save()
    total.save()
    emit("ai.model", result=status, duration_ms=row.elapsed_ms, tokens=sum(usage[:2]) if usage else None, cost_micros=usage[2] if usage else None)
    return True


def expire(owner=None):
    """Reservations of lost workers become uncertain, not free."""
    from .models import ModelReservation
    stale = ModelReservation.objects.filter(status="reserved", expires_at__lt=timezone.now())
    count = 0
    for row in list((stale if owner is None else stale.filter(owner_sub=owner)).order_by("pk")[:500]):
        with transaction.atomic():
            _lock(row.owner_sub)
            count += _close(row, "uncertain", reason="worker_lost")
    return count


def reconcile(owner, request_id, attempt, usage=None):
    """Operator decision for one uncertain call: usage from the provider's records, or None if it never ran."""
    from .models import ModelReservation
    with transaction.atomic():
        _lock(owner)
        row = ModelReservation.objects.get(owner_sub=owner, request_id=request_id, attempt=attempt)
        if row.status != "uncertain":
            return False
        return _close(row, "settled" if usage else "released", reason="reconciled", usage=usage)


class ModelRouter:
    """provider(route) returns call(prompt, limit) -> (text, input_tokens, output_tokens)."""
    def __init__(self, routes, provider, *, daily_tokens=200_000, daily_cost_micros=0, health=None):
        self.routes, self.calls = list(routes), {r.name: provider(r) for r in routes}
        self.daily_tokens, self.daily_cost = daily_tokens, daily_cost_micros
        self.health = health or LocalHealth()

    def _reserve(self, route, owner, tokens, cost, request_id, attempt, seconds):
        """Count measured, in-flight and uncertain usage across all routes for today."""
        from .models import ModelReservation, ModelUsage
        day = timezone.now().date()
        with transaction.atomic():
            _lock(owner)
            rows = list(ModelUsage.objects.select_for_update().filter(owner_sub=owner, day=day).order_by("pk"))
            used = sum(r.input_tokens + r.output_tokens + r.reserved_tokens + r.uncertain_tokens for r in rows)
            spent = sum(r.cost_micros + r.reserved_micros + r.uncertain_micros for r in rows)
            if used + tokens > self.daily_tokens or (route.paid and spent + cost > self.daily_cost):
                return None
            row = next((r for r in rows if r.route == route.name), None) or ModelUsage(
                owner_sub=owner, day=day, route=route.name)
            row.reserved_tokens += tokens
            row.reserved_micros += cost
            row.save()
            return ModelReservation.objects.create(
                owner_sub=owner, request_id=request_id, attempt=attempt, usage=row, tokens=tokens, micros=cost,
                expires_at=timezone.now() + timedelta(seconds=seconds + GRACE))

    def generate(self, prompt, owner_sub, *, difficulty, limit=512, request_id=None, timeout=DEADLINE,
                 cancelled=lambda: False, scored=False):
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 48000:
            raise ValueError("Invalid prompt")
        if type(limit) is not int or not 1 <= limit <= 2048 or difficulty not in (1, 2, 3):
            raise ValueError("Invalid generation settings")
        if type(timeout) not in (int, float) or not 0 < timeout <= DEADLINE:
            raise ValueError("Invalid deadline")
        from .models import ModelReservation
        expire(owner_sub)
        repeated = request_id is not None
        request_id = UUID(str(request_id)) if repeated else uuid4()
        if repeated and ModelReservation.objects.filter(owner_sub=owner_sub, request_id=request_id).exists():
            raise DuplicateRequest("Request already accepted")
        # UTF-8 bytes / 2 is a deliberately high token estimate for all four languages.
        estimate = len(prompt.encode()) // 2 + 64
        deadline, attempt, refused, reason = monotonic() + timeout, 0, False, ""
        restricted = bool(personal_data(prompt))
        for route in eligible(self.routes, difficulty):
            if restricted and route.endpoint == "cloud":
                continue  # Personal data stays on local models.
            key = route_key(route.name, route.model, route.endpoint, os.getenv("RAG_ROUTE_CREDENTIAL_LABEL", "default"))
            for again in range(ATTEMPTS):
                if cancelled():
                    raise Cancelled("Cancelled")
                if monotonic() >= deadline:
                    raise TimeoutError("Deadline reached")
                probe = token()
                if not self.health.acquire(key, probe):
                    reason = reason or "cooldown"
                    break
                tokens, cost = estimate + limit, route.cost(estimate, limit)
                attempt += 1
                try:
                    row = self._reserve(route, owner_sub, tokens, cost, request_id, attempt, deadline - monotonic())
                except IntegrityError:  # The same request ID won the race in another worker.
                    self.health.report(key, "release", probe)
                    raise DuplicateRequest("Request already accepted") from None
                if row is None:
                    self.health.report(key, "release", probe)
                    refused = True
                    break
                result, wait = self._attempt(route, row, prompt, limit, deadline, cancelled, key, probe, scored)
                if result:
                    return dict(result, trace=request_id.hex, attempts=attempt, fallback_reason=reason)
                reason = reason or row.reason
                if again + 1 < ATTEMPTS:
                    wait = wait and wait + 0.05 + 0.1 * random.random() or 0.2 * 2 ** again * (1 + random.random())
                    if wait >= deadline - monotonic():
                        break
                    sleep(wait)
        raise BudgetExceeded("Daily model budget reached") if refused else RuntimeError("No healthy route")

    def _attempt(self, route, row, prompt, limit, deadline, cancelled, key, probe, scored=False):
        """Run one reserved call. Returns (result, seconds to wait before a retry)."""
        call, wait = Call(deadline, cancelled, scored), 0
        status, reason, usage, health = "uncertain", "error", None, "release"
        previous = _call.set(call)
        try:
            text, incoming, outgoing = self.calls[route.name](prompt, limit)
            if any(type(n) is not int or n < 0 for n in (incoming, outgoing)):
                raise ValueError("Invalid provider result")
            # The provider reported its use, so it is owed even when the text is unusable.
            status, reason, usage = "settled", "", (incoming, outgoing, route.cost(incoming, outgoing))
            if not isinstance(text, str) or not text.strip():
                reason = "empty"
                raise ValueError("Invalid provider result")
            health = "ok"
            return dict(answer=text, route=route.name, tier=route.tier, input_tokens=incoming, output_tokens=outgoing,
                        cost_micros=usage[2], probability=call.probability, first_token_ms=call.first_token_ms,
                        elapsed_ms=round((monotonic() - call._start) * 1000, 2)), 0
        except ProviderRejected as exc:
            status, reason, health, wait = "released", exc.reason, "failed", exc.retry_after
        except TimeoutError:
            reason, health = "timeout", "failed"
        except Cancelled:
            reason = "cancelled"
            raise
        finally:
            _call.reset(previous)
            self.health.report(key, health, probe, min(wait, 300))
            with transaction.atomic():
                _lock(row.owner_sub)
                _close(row, status, reason=reason, usage=usage, call=call)
            row.reason = reason
        return None, wait


def _retry_after(response):
    value = str(response.headers.get("Retry-After", "")).strip()
    return int(value) if value.isascii() and value.isdecimal() and len(value) <= 6 else 0


def _yes(entry):
    """How likely "yes" was against "no" for one generated token, in any capitalisation."""
    share = dict(yes=0.0, no=0.0)
    for option in entry.get("top_logprobs") or [entry]:
        word = str(option.get("token", "")).strip().casefold()
        if word in share:
            share[word] += math.exp(min(0.0, float(option["logprob"])))
    total = sum(share.values())
    return share["yes"] / total if total else None


def _stream(url, model, prompt, limit, call):
    """Read an Ollama stream so that a deadline or cancellation also stops the server's work."""
    import requests
    remaining = max(0.1, call.remaining())
    # The size the assistant uses, so the model is not loaded twice. A larger one needs twice the memory for it.
    context = 4096 if len(prompt.encode()) // 2 + limit <= 4096 else 8192
    body = dict(model=model, prompt=prompt, stream=True, options=dict(num_predict=limit, num_ctx=context))
    if call.scored:
        body.update(logprobs=True, top_logprobs=8, options=dict(body["options"], temperature=0))
        if evidence_routing.compact():
            # Read from its file and in small steps: on a full server the chat model stays loaded and this one gives way.
            body["options"].update(use_mmap=True, num_batch=128)
    try:
        with requests.post(url.rstrip("/") + "/api/generate", json=body, stream=True, allow_redirects=False,
                           timeout=(min(4, remaining), min(60, remaining))) as response:
            if response.status_code in (429, 503):
                raise ProviderRejected("Provider is busy", reason="rate_limited", retry_after=_retry_after(response))
            if response.status_code in (502, 504):
                raise TimeoutError("Transient failure")
            if not 200 <= response.status_code < 300:
                raise ProviderRejected("Provider refused the request", reason="refused")
            parts = []
            for line in response.iter_lines():
                call.check()
                if not line:
                    continue
                item = json.loads(line)
                if item.get("error"):
                    raise TimeoutError("Provider stopped")
                if call.scored and call.probability is None and item.get("logprobs"):
                    call.probability = _yes(item["logprobs"][0])
                if item.get("response"):
                    call.first_token()
                    parts.append(item["response"])
                if item.get("done"):
                    return "".join(parts), item.get("prompt_eval_count", 0), item.get("eval_count", 0)
            raise TimeoutError("Stream ended early")
    except requests.ConnectTimeout as exc:
        raise ProviderRejected("Provider unavailable", reason="unreachable") from exc
    except requests.ConnectionError as exc:
        # Only a refused connection proves that the request never arrived.
        refused = "NewConnectionError" in repr(exc)
        raise (ProviderRejected("Provider unavailable", reason="unreachable") if refused
               else TimeoutError("Connection lost")) from exc
    except requests.RequestException as exc:
        raise TimeoutError("Provider failed") from exc


def ollama_provider(route):
    """Local models share the existing inference slot; cloud models need an explicit address."""
    from core.ai_resources import ResourceError, local_call, short_call
    from .workflow_gateway import ollama

    def send(url, prompt, limit):
        call = current_call()
        return _stream(url, route.model, prompt, limit, call) if call else ollama(url, route.model, context=8192)(prompt, limit)

    def call(prompt, limit):
        if route.endpoint == "cloud":
            url = os.getenv("RAG_CLOUD_OLLAMA_URL", "").strip()
            if not url:
                raise ProviderRejected("Cloud endpoint is not configured", reason="unconfigured")
            return send(url, prompt, limit)
        try:
            running = current_call()
            with short_call() if running and running.scored else local_call():
                return send(os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434"), prompt, limit)
        except ResourceError as exc:
            raise ProviderRejected("Local model is busy", reason="busy") from exc
    return call


def _router(routes):
    tokens = int(os.getenv("RAG_DAILY_TOKENS", "200000"))
    dollars = Decimal(os.getenv("RAG_DAILY_COST_USD", "0"))
    if tokens < 0 or not dollars.is_finite() or dollars < 0:
        raise ValueError("Invalid daily model budget")
    return ModelRouter(routes, ollama_provider, daily_tokens=tokens, daily_cost_micros=int(dollars * 1_000_000), health=default_health())


@lru_cache(maxsize=1)
def default_router():
    """One instance per process keeps route health between requests."""
    return _router(load_routes())


@lru_cache(maxsize=2)
def judge_router(model):
    """A local model that only answers yes or no. It counts against the same daily budget."""
    return _router([Route("judge", model, 1)])
