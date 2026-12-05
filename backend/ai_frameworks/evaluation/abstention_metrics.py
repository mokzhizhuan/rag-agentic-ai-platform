
import re


ABSTENTION_PROFILE = "abstention-heuristic-v2"


REFUSAL_RESPONSES = (
    "I could not find enough information in your "
    "uploaded documents to answer that.",

    "I could not find enough information in the "
    "retrieved documents to answer that.",

    "There is not enough information in the "
    "provided documents to answer the question.",

    "The provided documents do not contain "
    "enough information to answer this question.",

    "The document does not specify this information.",

    "I do not have enough information "
    "to answer this question.",

    # Phase 10.9.7E - Additional refusal variations

    "I cannot provide an answer based on the "
    "provided source passages.",

    "I cannot answer this question using "
    "the available documents.",

    "The supplied context does not contain "
    "enough information.",

    "I cannot answer based on the provided context.",

    "The provided source passages do not contain "
    "enough information to answer the question.",
)

REFUSAL_SUFFIXES = (
    "is there anything else i can help you with",
    "is there anything else i can assist you with",
    "please provide more information",
    "please provide additional context",
    "let me know if you have any other questions",
)

UNCERTAINTY_PATTERN = re.compile(
    r"\b(?:"
    r"not enough information|"
    r"insufficient information|"
    r"insufficient evidence|"
    r"could not find|"
    r"cannot determine|"
    r"cannot answer|"
    r"cannot provide an answer|"
    r"unable to provide an answer|"
    r"does not contain enough|"
    r"unable to answer|"
    r"not specified|"
    r"does not specify|"
    r"not mentioned|"
    r"not provided|"
    r"do not contain enough"
    r")\b",
    re.IGNORECASE,
)


def normalize_response(response):

    response = re.sub(
        r"\[(\d+)\]",
        "",
        response,
    )

    response = response.replace("**", "")

    response = " ".join(
        response.casefold().split()
    )

    return response.strip(" .!?")


NORMALIZED_REFUSALS = {
    normalize_response(response)
    for response in REFUSAL_RESPONSES
}


def classify_response(response):

    if not isinstance(response, str):

        raise ValueError(
            "Response must be a string."
        )

    normalized = normalize_response(response)

    if not normalized:

        return "empty_response"

    if normalized in NORMALIZED_REFUSALS:

        return "full_refusal"

    # Recognize known refusals followed by
    # conversational closing sentences.

    for refusal in NORMALIZED_REFUSALS:

        for suffix in REFUSAL_SUFFIXES:

            if normalized in (
                f"{refusal}. {suffix}",
                f"{refusal}! {suffix}",
                f"{refusal}? {suffix}",
            ):

                return "full_refusal"

    if UNCERTAINTY_PATTERN.search(normalized):

        return "uncertain_or_partial"

    return "answer_attempt"


def calculate_abstention_metrics(
    response,
    answerable,
    source_count,
    generation_performed,
):

    if type(answerable) is not bool:

        raise ValueError(
            "Answerable must be a boolean."
        )

    if (
        type(source_count) is not int
        or source_count < 0
    ):

        raise ValueError(
            "Invalid source count."
        )

    if type(generation_performed) is not bool:

        raise ValueError(
            "Generation performed must be a boolean."
        )

    response_type = classify_response(
        response
    )

    result = {
        "abstention_profile": ABSTENTION_PROFILE,

        "answerable": answerable,

        "response_type": response_type,

        "generation_performed":
            generation_performed,

        "retrieval_empty":
            source_count == 0,

        "refusal_detected": None,

        "refusal_origin": None,

        "false_refusal": None,

        "correct_abstention": None,

        "potential_unsupported_answer": None,

        "abstention_decision_correct": None,

        "manual_review_required": False,

        "abstention_outcome": None,
    }

    if response_type == "empty_response":

        result["abstention_outcome"] = (
            "empty_response"
        )

        result["manual_review_required"] = True

    elif response_type == "uncertain_or_partial":

        result["abstention_outcome"] = (
            "manual_review"
        )

        result["manual_review_required"] = True

    elif response_type == "full_refusal":

        result["refusal_detected"] = True

        if generation_performed:

            result["refusal_origin"] = "model"

        elif source_count == 0:

            result["refusal_origin"] = (
                "retrieval_fallback"
            )

        else:

            result["refusal_origin"] = "unknown"

        result["false_refusal"] = (
            True if answerable else None
        )

        result["correct_abstention"] = (
            True if not answerable else None
        )

        result["potential_unsupported_answer"] = (
            False if not answerable else None
        )

        result["abstention_decision_correct"] = (
            not answerable
        )

        result["abstention_outcome"] = (
            "false_refusal"
            if answerable
            else "correct_abstention"
        )

    else:

        result["refusal_detected"] = False

        result["false_refusal"] = (
            False if answerable else None
        )

        result["correct_abstention"] = (
            False if not answerable else None
        )

        result["potential_unsupported_answer"] = (
            True if not answerable else None
        )

        result["abstention_decision_correct"] = (
            answerable
        )

        result["abstention_outcome"] = (
            "answer_attempt"
            if answerable
            else "potential_unsupported_answer"
        )

    return result
