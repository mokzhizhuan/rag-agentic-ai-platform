"""Closed framework adapters over existing scoped execution pipelines."""

from dataclasses import dataclass
from types import MappingProxyType

from ai_frameworks.capabilities import ENGINES
from .contracts import ExecutionRequest


def run_scoped_capture(request):

    from ai_frameworks.benchmarks.runner import _run_benchmark

    return _run_benchmark(
        request.question,
        request.owner_sub,
        request.engine,
        provider="ollama",
        capture_context=True,
        document_ids=list(request.document_ids),
        grounded=True,
    )


@dataclass(frozen=True)
class FrameworkAdapter:

    engine: str

    def execute(self, request):

        if type(request) is not ExecutionRequest:
            raise ValueError("Invalid execution request.")

        if request.engine != self.engine:
            raise ValueError("Adapter identity mismatch.")

        return run_scoped_capture(request)


ADAPTERS = MappingProxyType({
    engine: FrameworkAdapter(engine)
    for engine in ENGINES
})


def get_adapter(engine):

    if type(engine) is not str or engine not in ADAPTERS:
        raise ValueError("Unknown execution adapter.")

    return ADAPTERS[engine]
