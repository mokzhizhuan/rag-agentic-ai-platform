
import os

from unittest.mock import patch

from django.test import SimpleTestCase

from chat import providers

from ai_frameworks import langchain_prompts

from ai_frameworks.evaluation.application_capture import (
    ENGINES,
)

from ai_frameworks.evaluation.application_dataset import (
    APPLICATION_TEST_CASES,
)

from ai_frameworks.evaluation.models import (
    EvaluationResponse,
)

from ai_frameworks.evaluation.management.commands.import_evaluation import (
    ENGINES as IMPORT_ENGINES,
)

from ai_frameworks.evaluation.generation_prompt_test import (
    GROUNDED_PROMPT_V2,
    run_prompt_test,
)

from ai_frameworks.llamaindex_prompts import (
    build_llamaindex_messages,
)


PASSAGES = [
    {
        "document_id": 5,
        "filename": "test.txt",
        "page": None,
        "chunk_index": 0,
        "text": "TextNode stores text and associated metadata.",
        "similarity": 0.9,
    }
]

QUESTION = "What does TextNode store in LlamaIndex?"


class LlamaIndexEvaluationTests(SimpleTestCase):

    def test_capture_framework_registered(self):

        self.assertEqual(
            set(ENGINES),
            {
                "custom",
                "langchain",
                "langgraph",
                "llamaindex",
                "langflow",
            },
        )

    def test_import_framework_registered(self):

        self.assertIn(
            "llamaindex",
            IMPORT_ENGINES,
        )

    def test_model_framework_registered(self):

        field = EvaluationResponse._meta.get_field(
            "engine"
        )

        self.assertIn(
            ("llamaindex", "LlamaIndex"),
            field.choices,
        )

    def test_dataset_size(self):

        self.assertEqual(
            len(APPLICATION_TEST_CASES),
            10,
        )

        ids = [
            case["id"]
            for case in APPLICATION_TEST_CASES
        ]

        self.assertEqual(
            len(set(ids)),
            10,
        )

    def test_textnode_reference(self):

        case = next(
            item
            for item in APPLICATION_TEST_CASES
            if item["id"] == "R10-textnode"
        )

        self.assertTrue(case["answerable"])

        self.assertEqual(
            case["reference"],
            "TextNode stores text and associated metadata.",
        )

    def test_original_prompt_parity(self):

        custom = providers.build_messages(
            QUESTION,
            PASSAGES,
            [],
        )

        llamaindex = [
            {
                "role": message.role.value,
                "content": message.content,
            }
            for message in build_llamaindex_messages(
                QUESTION,
                PASSAGES,
                [],
            )
        ]

        self.assertEqual(
            custom,
            llamaindex,
        )

    @patch.object(
        providers,
        "SYSTEM_PROMPT",
        GROUNDED_PROMPT_V2,
    )
    def test_grounded_v2_prompt_parity(self):

        custom = providers.build_messages(
            QUESTION,
            PASSAGES,
            [],
        )

        llamaindex = [
            {
                "role": message.role.value,
                "content": message.content,
            }
            for message in build_llamaindex_messages(
                QUESTION,
                PASSAGES,
                [],
            )
        ]

        self.assertEqual(
            custom,
            llamaindex,
        )

        self.assertIn(
            GROUNDED_PROMPT_V2,
            llamaindex[0]["content"],
        )

    @patch(
        "ai_frameworks.evaluation.generation_prompt_test."
        "run_application_capture"
    )
    def test_prompt_restoration(self, capture):

        original_custom = providers.SYSTEM_PROMPT

        original_langchain = (
            langchain_prompts.SYSTEM_PROMPT
        )

        original_profile = os.environ.get(
            "RAG_GENERATION_PROMPT_PROFILE"
        )

        def verify_capture():

            self.assertEqual(
                providers.SYSTEM_PROMPT,
                GROUNDED_PROMPT_V2,
            )

            self.assertEqual(
                langchain_prompts.SYSTEM_PROMPT,
                GROUNDED_PROMPT_V2,
            )

            self.assertEqual(
                os.environ.get(
                    "RAG_GENERATION_PROMPT_PROFILE"
                ),
                "grounded-v2",
            )

        capture.side_effect = verify_capture

        run_prompt_test()

        capture.assert_called_once()

        self.assertEqual(
            providers.SYSTEM_PROMPT,
            original_custom,
        )

        self.assertEqual(
            langchain_prompts.SYSTEM_PROMPT,
            original_langchain,
        )

        self.assertEqual(
            os.environ.get(
                "RAG_GENERATION_PROMPT_PROFILE"
            ),
            original_profile,
        )
