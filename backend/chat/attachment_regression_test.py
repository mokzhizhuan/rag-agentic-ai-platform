
"""Regression tests for temporary chat attachments."""

import json
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TransactionTestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from chat.attachments import extract_chat_files
from chat.models import (
    Conversation,
    ChatMessage,
    SavedAttachment,
)
from chat.views import ask_stream
from core.test_people import USER, people


OWNER = "phase11-attachment-test-owner"
CODE = "TEMP-ATTACHMENT-8624"
ANSWER = f"The verification code is {CODE}."


@people()
class AttachmentRegressionTests(TransactionTestCase):
    def test_nul_characters_are_removed(self):
        files = [SimpleUploadedFile('notes.txt', b'\x00\x00 Leave is 27 days.')]
        self.assertNotIn('\x00', extract_chat_files(files)[0]['text'])

    def setUp(self):
        self.factory = APIRequestFactory()

        self.user = SimpleNamespace(
            sub=OWNER,
            is_authenticated=True, roles=[USER],
        )

        # Isolate file storage from existing application media.
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)

        media_settings = self.settings(
            MEDIA_ROOT=self.media.name,
        )
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        # Prevent external observability calls.
        recorder = patch("chat.views.record")
        recorder.start()
        self.addCleanup(recorder.stop)

        # Prevent real model configuration dependencies.
        settings_patch = patch(
            "chat.views.chat_settings",
            return_value=("ollama", "test-model"),
        )
        settings_patch.start()
        self.addCleanup(settings_patch.stop)

        # Avoid direct PostgreSQL checkpoint connections.
        lock_patch = patch(
            "chat.views.locked_thread",
            side_effect=lambda *args: nullcontext(
                "synthetic-test-thread"
            ),
        )
        lock_patch.start()
        self.addCleanup(lock_patch.stop)

        checkpoint_patch = patch(
            "chat.views.delete_checkpoints"
        )
        checkpoint_patch.start()
        self.addCleanup(checkpoint_patch.stop)

    def make_file(
        self,
        name="synthetic.txt",
        content=None,
    ):
        if content is None:
            content = (
                f"Verification Code: {CODE}"
            ).encode("utf-8")

        return SimpleUploadedFile(
            name,
            content,
            content_type="text/plain",
        )

    def make_request(self, engine, files):
        request = self.factory.post(
            "/api/chat/ask-stream/",
            {
                "question": (
                    "What is the verification code "
                    "in the attached document?"
                ),
                "provider": "ollama",
                "engine": engine,
                "mode": "rag",
                "files": files,
            },
            format="multipart",
            HTTP_ACCEPT="text/event-stream",
        )

        force_authenticate(
            request,
            user=self.user,
        )

        return ask_stream(request)

    def read_events(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.streaming)

        try:
            raw = b"".join(
                response.streaming_content
            ).decode("utf-8")
        finally:
            response.close()

        events = []

        for frame in raw.split("\n\n"):
            if not frame.strip():
                continue

            event = None
            data = []

            for line in frame.splitlines():
                if line.startswith("event:"):
                    event = line[6:].strip()

                elif line.startswith("data:"):
                    data.append(line[5:].lstrip())

            if event and data:
                events.append(
                    (
                        event,
                        json.loads("\n".join(data)),
                    )
                )

        return events

    def assert_successful_attachment(
        self,
        events,
        expected_count=1,
    ):
        event_names = [
            name for name, payload in events
        ]

        self.assertNotIn("error", event_names)
        self.assertIn("sources", event_names)
        self.assertIn("done", event_names)

        sources = next(
            payload["sources"]
            for name, payload in events
            if name == "sources"
        )

        self.assertEqual(
            len(sources),
            expected_count,
        )

        for source in sources:
            self.assertTrue(source["attachment"])
            self.assertEqual(source["similarity"], 1.0)
            self.assertIsNone(source["saved_file_id"])
            self.assertEqual(source["document_id"], 0)

        conversation = Conversation.objects.get(
            owner_sub=OWNER
        )

        assistant = ChatMessage.objects.get(
            conversation=conversation,
            role="assistant",
        )

        self.assertEqual(assistant.content, ANSWER)
        self.assertEqual(assistant.sources, sources)

        self.assertFalse(
            SavedAttachment.objects.exists()
        )

        stored_files = [
            path
            for path in Path(self.media.name).rglob("*")
            if path.is_file()
        ]

        self.assertEqual(stored_files, [])

        return sources

    def run_non_graph(self, engine, files):
        with patch(
            "chat.views.stream_with_engine",
            return_value=iter([ANSWER]),
        ) as generation:

            response = self.make_request(
                engine,
                files,
            )

            events = self.read_events(response)

            sources = self.assert_successful_attachment(
                events,
                expected_count=len(files),
            )

            generation.assert_called_once()

            args = generation.call_args.args
            kwargs = generation.call_args.kwargs

            passages = args[1]

            self.assertEqual(
                len(passages),
                len(files),
            )

            self.assertEqual(
                kwargs["engine"],
                engine,
            )

            for passage in passages:
                self.assertTrue(passage["attachment"])
                self.assertIsNone(
                    passage["saved_file_id"]
                )

            return sources

    # AT-001
    def test_temporary_extraction_contract(self):
        result = extract_chat_files(
            [self.make_file()]
        )

        self.assertEqual(len(result), 1)

        self.assertEqual(
            set(result[0].keys()),
            {"filename", "text"},
        )

        self.assertIn(
            CODE,
            result[0]["text"],
        )

    # AT-002
    def test_custom_attachment_streaming(self):
        sources = self.run_non_graph(
            "custom",
            [self.make_file()],
        )

        self.assertIn(
            CODE,
            sources[0]["excerpt"],
        )

    # AT-003
    def test_langgraph_attachment_streaming(self):

        def fake_graph(*args, **kwargs):
            self.assertEqual(args[1], OWNER)

            passages = kwargs["attachment_passages"]

            self.assertEqual(len(passages), 1)
            self.assertTrue(passages[0]["attachment"])

            self.assertIsNone(
                passages[0]["saved_file_id"]
            )

            yield {
                "type": "graph_route",
                "payload": {
                    "route": "knowledge_search",
                },
            }

            yield {
                "type": "graph_sources",
                "payload": {
                    "sources": passages,
                },
            }

            yield {
                "type": "token",
                "payload": {
                    "text": ANSWER,
                },
            }

            yield {
                "type": "graph_answer",
                "payload": {
                    "answer": ANSWER,
                },
            }

        with patch(
            "chat.views.stream_graph_events",
            side_effect=fake_graph,
        ) as graph:

            response = self.make_request(
                "langgraph",
                [self.make_file()],
            )

            events = self.read_events(response)

            self.assert_successful_attachment(events)

            graph.assert_called_once()

    # AT-004
    def test_langchain_attachment_streaming(self):
        self.run_non_graph(
            "langchain",
            [self.make_file()],
        )

    # AT-005
    def test_llamaindex_attachment_streaming(self):
        self.run_non_graph(
            "llamaindex",
            [self.make_file()],
        )

    # AT-006
    def test_multiple_attachments(self):
        sources = self.run_non_graph(
            "custom",
            [
                self.make_file("first.txt"),
                self.make_file(
                    "second.txt",
                    b"Second synthetic document.",
                ),
            ],
        )

        self.assertEqual(
            {source["filename"] for source in sources},
            {"first.txt", "second.txt"},
        )

    def assert_invalid_attachment(self, files):
        with patch(
            "chat.views.stream_with_engine"
        ) as generation:

            response = self.make_request(
                "custom",
                files,
            )

            self.assertEqual(
                response.status_code,
                400,
            )

            generation.assert_not_called()

        self.assertFalse(
            Conversation.objects.exists()
        )

        self.assertFalse(
            SavedAttachment.objects.exists()
        )

    # AT-007
    def test_unsupported_attachment_rejected(self):
        self.assert_invalid_attachment(
            [
                self.make_file(
                    "unsupported.exe",
                    b"synthetic data",
                )
            ]
        )

    # AT-008
    def test_empty_attachment_rejected(self):
        self.assert_invalid_attachment(
            [self.make_file("empty.txt", b"")]
        )

    # AT-009
    def test_attachment_count_limit(self):
        self.assert_invalid_attachment(
            [
                self.make_file(f"file-{i}.txt")
                for i in range(4)
            ]
        )
