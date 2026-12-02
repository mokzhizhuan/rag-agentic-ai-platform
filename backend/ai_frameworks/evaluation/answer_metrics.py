
from .guarded_metrics import (
    GuardedFactualCorrectness,
)

from .unified_metrics import (
    UnifiedFaithfulness,
)

from .evaluation_prompts import (
    configure_evaluation_prompts,
)

from .evaluation_prompts_v3 import (
    configure_evaluation_prompts_v3,
    configure_evaluation_prompts_v3_1,
)


SUPPORTED_ANSWER_PROFILES = (
    "local-unified-v2",
    "local-unified-v3",
    "local-unified-v3.1",
    "local-unified-id-v1",
    "local-unified-id-v2",
)


def build_answer_metrics(
    judge,
    profile="local-unified-v2",
):

    if profile not in SUPPORTED_ANSWER_PROFILES:

        raise ValueError(
            "Unsupported answer evaluation profile."
        )

    if profile == "local-unified-id-v2":

        from .id_metrics import (
            IdentityFaithfulnessV2,
            IdentityFactualCorrectnessV2,
        )

        correctness_class = (
            IdentityFactualCorrectnessV2
        )

        faithfulness_class = (
            IdentityFaithfulnessV2
        )

    elif profile == "local-unified-id-v1":

        from .id_metrics import (
            IdentityFaithfulness,
            IdentityFactualCorrectness,
        )

        correctness_class = (
            IdentityFactualCorrectness
        )

        faithfulness_class = (
            IdentityFaithfulness
        )

    else:

        correctness_class = (
            GuardedFactualCorrectness
        )

        faithfulness_class = (
            UnifiedFaithfulness
        )

    correctness = correctness_class(
        llm=judge,
        mode="f1",
        atomicity="high",
        coverage="high",
    )

    faithfulness = faithfulness_class(
        llm=judge,
        claim_decomposer=correctness,
    )

    prompt_configurators = {
        "local-unified-v2":
            configure_evaluation_prompts,

        "local-unified-v3":
            configure_evaluation_prompts_v3,

        "local-unified-v3.1":
            configure_evaluation_prompts_v3_1,

        "local-unified-id-v1":
            configure_evaluation_prompts_v3,

        "local-unified-id-v2":
            configure_evaluation_prompts_v3,
    }

    configure = prompt_configurators[
        profile
    ]

    faithfulness, correctness = configure(
        faithfulness,
        correctness,
    )

    return {
        "faithfulness": faithfulness,
        "factual_correctness": correctness,
    }
