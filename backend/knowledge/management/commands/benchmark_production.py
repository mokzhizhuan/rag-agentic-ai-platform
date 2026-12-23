"""Trusted operator command. Measures retrieval only; no answers are generated."""
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from ... import adaptive_agent, graph_store, ml_search

ENGINES = {"ml": lambda *a, **k: ml_search.search(*a, **k), "graph": lambda *a, **k: graph_store.retrieve(*a, **k),
           "agent": lambda *a, **k: adaptive_agent.run(*a, **k)}


def peak_memory_mb():
    try:
        import resource
    except ImportError:  # Windows outside the container
        return None
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


class Command(BaseCommand):
    help = "Measure latency, throughput and errors, and fail when a target is missed"

    def add_arguments(self, parser):
        parser.add_argument("--owner", required=True)
        parser.add_argument("--documents", nargs="+", type=int, required=True)
        parser.add_argument("--question", action="append", required=True, help="Repeat for a mixed workload")
        parser.add_argument("--modes", nargs="+", choices=list(ENGINES), default=list(ENGINES))
        parser.add_argument("--concurrency", nargs="+", type=int, default=[1, 2, 4])
        parser.add_argument("--requests", type=int, default=20)
        parser.add_argument("--max-p95-ms", type=float, default=3000)

    def handle(self, owner, documents, question, modes, concurrency, requests, max_p95_ms, **options):
        if not 1 <= requests <= 1000 or any(not 1 <= n <= 16 for n in concurrency):
            raise CommandError("Use 1-1000 requests and concurrency 1-16")

        def call(mode, number, cold):
            if cold:
                ml_search.reset()
            start = time.perf_counter()
            try:
                ENGINES[mode](question[number % len(question)], owner, document_ids=documents)
                return (time.perf_counter() - start) * 1000, None
            except Exception as exc:
                return (time.perf_counter() - start) * 1000, type(exc).__name__

        results = []
        for mode in modes:
            # Cold clears query and index caches before every request.
            for cold, workers in [(True, 1)] + [(False, n) for n in concurrency]:
                if not cold:
                    for number in range(len(question)):
                        call(mode, number, False)
                start = time.perf_counter()
                with ThreadPoolExecutor(workers) as pool:
                    rows = list(pool.map(lambda n: call(mode, n, cold), range(requests)))
                    elapsed = time.perf_counter() - start
                    # Close each worker's own database connection.
                    list(pool.map(lambda _: (time.sleep(.01), connection.close()), range(workers * 2)))
                times = sorted(ms for ms, _ in rows)
                errors = [error for _, error in rows if error]
                results.append(dict(
                    mode=mode, cache="cold" if cold else "warm", concurrency=workers, requests=requests,
                    errors=len(errors), error_types=sorted(set(errors)),
                    p50_ms=round(times[math.ceil(.5 * requests) - 1], 2),
                    p95_ms=round(times[math.ceil(.95 * requests) - 1], 2),
                    requests_per_second=round(requests / elapsed, 1)))
        passed = all(not r["errors"] and r["p95_ms"] <= max_p95_ms for r in results)
        self.stdout.write(json.dumps(dict(target_p95_ms=max_p95_ms, passed=passed,
                                          peak_memory_mb=peak_memory_mb(), results=results), indent=2))
        if not passed:
            raise CommandError("Production targets were not met")
