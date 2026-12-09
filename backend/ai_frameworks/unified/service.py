"""Internal local execution service; no public endpoint or durable state."""

from time import monotonic

from billiard.exceptions import SoftTimeLimitExceeded

from .adapters import get_adapter
from .contracts import (
    ExecutionRequest,
    ExecutionResult,
    EvidenceReference,
    MAX_SOURCES,
    MAX_ANSWER,
)


def local_configuration(request):

    from ai_frameworks.evaluation.quality_capture import configuration

    return configuration([request.engine], False)


def authorize_scope(request, config):

    from knowledge.document_scope import validate_document_scope

    validate_document_scope(
        request.owner_sub,
        list(request.document_ids),
        "ollama",
        config["embedding_model"],
    )


def authorize_evidence(request, references, config, contexts):

    from knowledge.models import KnowledgeChunk
    from knowledge.document_scope import apply_document_scope

    base = apply_document_scope(
        KnowledgeChunk.objects.all(),
        request.owner_sub,
        list(request.document_ids),
        "ollama",
        config["embedding_model"],
    )

    from ai_frameworks.langgraph_agent.security import safe_text

    if len(references) != len(contexts):
        raise ValueError("Evidence count mismatch.")

    if len(set(references)) != len(references):
        raise ValueError("Duplicate evidence.")

    for ref, context in zip(references, contexts):

        safe_text(context, 24000)

        chunk = base.get(
            document_id=ref.document_id,
            index=ref.chunk_index,
        )

        original = safe_text(chunk.text, 65536)
        normalized = " ".join(original.split())

        if " ".join(context.split()) in normalized:
            continue

        # Compressed contexts may contain ordered, noncontiguous excerpts.
        offset = 0

        for part in context.splitlines():

            part = " ".join(part.split())

            if not part:
                continue

            position = normalized.find(part, offset)

            if position < 0:
                raise ValueError("Evidence content changed.")

            offset = position + len(part)


def normalize_result(request, raw, config, duration):

    from knowledge.grounding import ABSTENTION

    if type(raw) is not dict:
        raise ValueError("Invalid adapter result.")

    expected_model = (
        config["langflow"]["model_label"]
        if request.engine == "langflow"
        else config["generation_model"]
    )

    if (
        raw.get("engine") != request.engine
        or raw.get("provider") != request.provider
        or raw.get("model") != expected_model
    ):
        raise ValueError("Adapter result identity mismatch.")

    sources = raw.get("sources")
    contexts = raw.get("retrieved_contexts")

    if (
        type(sources) is not list
        or len(sources) > MAX_SOURCES
        or type(contexts) is not list
        or len(contexts) != len(sources)
        or any(type(c) is not str for c in contexts)
        or sum(map(len, contexts)) > 24000
    ):
        raise ValueError("Invalid bounded capture.")

    refs = []

    for source in sources:

        if type(source) is not dict:
            raise ValueError("Invalid source.")

        ref = EvidenceReference(
            source.get("document_id"),
            source.get("chunk_index"),
        )

        if ref.document_id not in request.document_ids:
            raise ValueError("Evidence escaped document scope.")

        refs.append(ref)

    answer = raw.get("answer")

    if (
        type(answer) is not str
        or not answer.strip()
        or len(answer) > MAX_ANSWER
    ):
        raise ValueError("Invalid execution answer.")

    generated = raw.get("generation_performed")

    if type(generated) is not bool:
        raise ValueError("Invalid generation result.")

    abstained = answer.strip() == ABSTENTION

    if not abstained and (not generated or not refs):
        raise ValueError("Unsupported answer.")

    from knowledge.grounding import validate_grounded_answer
    from ai_frameworks.langgraph_agent.security import safe_text

    safe_text(answer, MAX_ANSWER)

    grounding = raw.get("grounding_status")

    allowed_answers = (
        "literal_match",
        "extractive_fallback",
    )

    allowed_abstentions = (
        "insufficient_evidence",
        "model_abstained",
        "fallback_abstained",
        "abstained",
    )

    if type(grounding) is not str:
        raise ValueError("Missing grounding outcome.")

    authorize_evidence(request, refs, config, contexts)

    registry = [
        {
            "citation_id": index,
            "excerpts": [context],
        }
        for index, context in enumerate(contexts, 1)
    ]

    if (
        grounding == "workflow_output_unverified"
        and request.engine == "langflow"
        and generated
    ):

        if abstained:
            grounding = "model_abstained"

        elif validate_grounded_answer(answer, registry)["status"] == "literal_match":
            grounding = "literal_match"

        else:
            from knowledge.chat_grounding import fallback_excerpts

            answer = fallback_excerpts(
                request.question, registry
            )

            abstained = answer == ABSTENTION

            if abstained:
                grounding = "fallback_abstained"
            else:
                if validate_grounded_answer(
                    answer, registry
                )["status"] != "literal_match":
                    raise ValueError(
                        "Invalid extractive fallback."
                    )

                grounding = "extractive_fallback"

    elif abstained:

        if grounding not in allowed_abstentions:
            raise ValueError("Invalid abstention outcome.")

        if grounding == "insufficient_evidence" and generated:
            raise ValueError("Unexpected generation.")

        if grounding in ("model_abstained", "fallback_abstained") and not generated:
            raise ValueError("Missing generation.")

    else:

        if grounding not in allowed_answers:
            raise ValueError("Unverified grounding outcome.")

        if validate_grounded_answer(answer, registry)["status"] != "literal_match":
            raise ValueError("Answer failed grounding validation.")

    return ExecutionResult(
        engine=request.engine,
        provider=request.provider,
        status="abstained" if abstained else "completed",
        model=expected_model,
        answer=answer,
        evidence=tuple(refs),
        generation_performed=generated,
        grounding_status=grounding,
        duration_ms=duration,
    )


def never_cancel():

    return False


def execute(request, *, cancelled=never_cancel):

    if type(request) is not ExecutionRequest:
        raise ValueError("Invalid execution request.")

    if not callable(cancelled):
        raise ValueError("Invalid cancellation callback.")

    started = monotonic()

    def elapsed():

        return round((monotonic() - started) * 1000, 3)

    def failure(code):

        return ExecutionResult(
            engine=request.engine,
            provider=request.provider,
            status="cancelled" if code == "cancelled" else "failed",
            duration_ms=elapsed(),
            error_code=code,
        )

    stage = "configuration_invalid"

    try:

        if cancelled():
            return failure("cancelled")

        config = local_configuration(request)

        stage = "scope_unavailable"
        authorize_scope(request, config)

        if cancelled():
            return failure("cancelled")

        stage = "execution_failed"
        raw = get_adapter(request.engine).execute(request)

        if cancelled():
            return failure("cancelled")

        stage = "configuration_invalid"

        if local_configuration(request) != config:
            return failure(stage)

        stage = "scope_unavailable"
        authorize_scope(request, config)

        stage = "invalid_result"

        result = normalize_result(
            request, raw, config, elapsed()
        )

        if cancelled():
            return failure("cancelled")

        return result

    except SoftTimeLimitExceeded:

        # Durable callers must handle uncertain execution themselves.
        raise

    except Exception:

        # Never return raw upstream errors, prompts or credentials.
        return failure(stage)
