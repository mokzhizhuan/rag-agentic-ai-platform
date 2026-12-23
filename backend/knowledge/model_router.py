"""Route generation to the cheapest capable model within a persistent daily budget.

Token reservations are taken before each call under a row lock, so parallel
workers cannot overspend together. Prompts and answers are never stored.
Costs are integers in millionths of a dollar; local models cost nothing.
"""
import json
import os
import re
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from functools import lru_cache
from time import monotonic, sleep
from uuid import uuid4

from django.db import connection, transaction
from django.utils import timezone

from .governance import personal_data
from .query_profile import profile

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,59}")


class BudgetExceeded(RuntimeError):
    """The owner's daily allowance does not cover any capable route."""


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


class ModelRouter:
    """provider(route) returns call(prompt, limit) -> (text, input_tokens, output_tokens)."""
    def __init__(self, routes, provider, *, daily_tokens=200_000, daily_cost_micros=0):
        self.routes, self.calls = list(routes), {r.name: provider(r) for r in routes}
        self.daily_tokens, self.daily_cost = daily_tokens, daily_cost_micros
        self.health = {}

    def _reserve(self, route, owner, tokens, cost):
        """Count finished and in-flight usage across all routes for today."""
        from .models import ModelUsage
        day = timezone.now().date()
        with transaction.atomic():
            with connection.cursor() as cursor:  # One reservation at a time per owner.
                cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ["model-usage:" + owner])
            rows = list(ModelUsage.objects.select_for_update().filter(owner_sub=owner, day=day).order_by("pk"))
            used = sum(r.input_tokens + r.output_tokens + r.reserved_tokens for r in rows)
            spent = sum(r.cost_micros + r.reserved_micros for r in rows)
            if used + tokens > self.daily_tokens or (route.paid and spent + cost > self.daily_cost):
                return None
            row = next((r for r in rows if r.route == route.name), None) or ModelUsage(
                owner_sub=owner, day=day, route=route.name)
            row.reserved_tokens += tokens
            row.reserved_micros += cost
            row.save()
            return row.pk

    @staticmethod
    def _settle(pk, tokens, cost, usage):
        """Replace a reservation with actual usage; usage is None when the call failed."""
        from .models import ModelUsage
        with transaction.atomic():
            row = ModelUsage.objects.select_for_update().get(pk=pk)
            row.reserved_tokens -= tokens
            row.reserved_micros -= cost
            row.calls += 1
            if usage is None:
                row.failures += 1
            else:
                row.input_tokens += usage[0]
                row.output_tokens += usage[1]
                row.cost_micros += usage[2]
            row.save()

    def generate(self, prompt, owner_sub, *, difficulty, limit=512):
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 48000:
            raise ValueError("Invalid prompt")
        if type(limit) is not int or not 1 <= limit <= 2048 or difficulty not in (1, 2, 3):
            raise ValueError("Invalid generation settings")
        # UTF-8 bytes / 2 is a deliberately high token estimate for all four languages.
        estimate = len(prompt.encode()) // 2 + 64
        refused, trace = False, uuid4().hex
        restricted = bool(personal_data(prompt))
        for route in eligible(self.routes, difficulty):
            if restricted and route.endpoint == "cloud":
                continue  # Personal data stays on local models.
            for _ in range(2):
                failures, until = self.health.get(route.name, (0, 0))
                if until > monotonic():
                    break
                tokens, cost = estimate + limit, route.cost(estimate, limit)
                pk = self._reserve(route, owner_sub, tokens, cost)
                if pk is None:
                    refused = True
                    break
                usage, start = None, monotonic()
                try:
                    text, incoming, outgoing = self.calls[route.name](prompt, limit)
                    if (not isinstance(text, str) or not text.strip()
                            or any(type(n) is not int or n < 0 for n in (incoming, outgoing))):
                        raise ValueError("Invalid provider result")
                    usage = incoming, outgoing, route.cost(incoming, outgoing)
                except TimeoutError:
                    failures += 1
                    self.health[route.name] = failures, monotonic() + 30 if failures >= 2 else 0
                finally:
                    self._settle(pk, tokens, cost, usage)
                if usage:
                    self.health[route.name] = 0, 0
                    return dict(answer=text, route=route.name, tier=route.tier, input_tokens=incoming,
                                output_tokens=outgoing, cost_micros=usage[2], trace=trace,
                                elapsed_ms=round((monotonic() - start) * 1000, 2))
                sleep(0.2)
        raise BudgetExceeded("Daily model budget reached") if refused else RuntimeError("No healthy route")


def ollama_provider(route):
    """Local models share the existing inference slot; cloud models need an explicit address."""
    from core.ai_resources import local_call
    from .workflow_gateway import ollama

    def call(prompt, limit):
        if route.endpoint == "cloud":
            url = os.getenv("RAG_CLOUD_OLLAMA_URL", "").strip()
            if not url:
                raise TimeoutError("Cloud endpoint is not configured")
            return ollama(url, route.model, context=8192)(prompt, limit)
        with local_call():
            url = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
            return ollama(url, route.model, context=8192)(prompt, limit)
    return call


@lru_cache(maxsize=1)
def default_router():
    """One instance per process keeps route health between requests."""
    tokens = int(os.getenv("RAG_DAILY_TOKENS", "200000"))
    dollars = Decimal(os.getenv("RAG_DAILY_COST_USD", "0"))
    if tokens < 0 or not dollars.is_finite() or dollars < 0:
        raise ValueError("Invalid daily model budget")
    return ModelRouter(load_routes(), ollama_provider, daily_tokens=tokens,
                       daily_cost_micros=int(dollars * 1_000_000))
