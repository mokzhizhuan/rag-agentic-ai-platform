"""Immutable, bounded internal execution contracts."""

from dataclasses import dataclass, field
from math import isfinite

from ai_frameworks.capabilities import require_capability
from ai_frameworks.langgraph_agent.security import safe_text, safe_owner

SCHEMA = "unified-execution-v1"
MAX_ANSWER = 16000
MAX_SOURCES = 20

ERROR_CODES = frozenset({
    "configuration_invalid",
    "scope_unavailable",
    "execution_failed",
    "invalid_result",
    "cancelled",
})


@dataclass(frozen=True)
class ExecutionRequest:

    owner_sub: str = field(repr=False)
    question: str = field(repr=False)
    engine: str
    document_ids: tuple
    provider: str = "ollama"
    operation: str = "standard_rag"

    def __post_init__(self):

        safe_owner(self.owner_sub)
        safe_text(self.question, 1000, minimum=2)

        if self.operation != "standard_rag":
            raise ValueError("Unsupported unified operation.")

        if self.provider != "ollama":
            raise ValueError("Local provider required.")

        require_capability(
            self.operation, self.engine, self.provider
        )

        ids = self.document_ids

        if (
            type(ids) is not tuple
            or not 1 <= len(ids) <= MAX_SOURCES
            or any(
                type(x) is not int
                or not 1 <= x <= 2147483647
                for x in ids
            )
            or len(set(ids)) != len(ids)
        ):
            raise ValueError("Invalid document scope.")

        object.__setattr__(
            self, "document_ids", tuple(sorted(ids))
        )


@dataclass(frozen=True)
class EvidenceReference:

    document_id: int
    chunk_index: int

    def __post_init__(self):

        if (
            type(self.document_id) is not int
            or not 1 <= self.document_id <= 2147483647
            or type(self.chunk_index) is not int
            or not 0 <= self.chunk_index <= 2147483647
        ):
            raise ValueError("Invalid evidence reference.")


@dataclass(frozen=True)
class ExecutionResult:

    engine: str
    provider: str
    status: str
    duration_ms: float

    model: str = ""
    answer: str = field(default="", repr=False)
    evidence: tuple = ()
    generation_performed: bool = False
    grounding_status: str = ""
    error_code: str = ""

    def __post_init__(self):

        require_capability(
            "standard_rag", self.engine, self.provider
        )

        if self.provider != "ollama":
            raise ValueError("Local result required.")

        if self.status not in (
            "completed", "abstained", "cancelled", "failed"
        ):
            raise ValueError("Invalid execution status.")

        if (
            type(self.duration_ms) not in (int, float)
            or not isfinite(self.duration_ms)
            or self.duration_ms < 0
        ):
            raise ValueError("Invalid duration.")

        if type(self.generation_performed) is not bool:
            raise ValueError("Invalid generation status.")

        safe_text(self.model, 120, minimum=0, multiline=False)
        safe_text(self.answer, MAX_ANSWER, minimum=0)
        safe_text(
            self.grounding_status,
            80, minimum=0, multiline=False
        )

        if (
            type(self.evidence) is not tuple
            or len(self.evidence) > MAX_SOURCES
            or any(
                type(x) is not EvidenceReference
                for x in self.evidence
            )
            or len(set(self.evidence)) != len(self.evidence)
        ):
            raise ValueError("Invalid result evidence.")

        if self.status in ("failed", "cancelled"):

            if self.error_code not in ERROR_CODES:
                raise ValueError("Invalid error code.")

            if (
                self.answer or self.evidence or self.model
                or self.grounding_status
                or self.generation_performed
            ):
                raise ValueError("Unsafe failure result.")

            if (
                self.status == "cancelled"
                and self.error_code != "cancelled"
            ):
                raise ValueError("Invalid cancellation result.")

            if (
                self.status == "failed"
                and self.error_code == "cancelled"
            ):
                raise ValueError("Invalid failure result.")

        elif self.error_code or not self.answer or not self.model:

            raise ValueError("Invalid successful result.")

    def as_dict(self):

        return {
            "schema": SCHEMA,
            "engine": self.engine,
            "provider": self.provider,
            "status": self.status,
            "model": self.model,
            "answer": self.answer,
            "evidence": [
                {
                    "document_id": row.document_id,
                    "chunk_index": row.chunk_index,
                }
                for row in self.evidence
            ],
            "generation_performed": self.generation_performed,
            "grounding_status": self.grounding_status,
            "duration_ms": self.duration_ms,
            "error_code": self.error_code,
        }
