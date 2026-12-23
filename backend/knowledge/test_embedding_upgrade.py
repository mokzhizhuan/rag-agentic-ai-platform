"""Changing the embedding model: long-text handling and safe re-indexing."""
import math
import os
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from core.authentication import TokenUser
from core.rbac_policy import ROUTES
from . import embeddings, reindex
from .models import KnowledgeChunk, KnowledgeDocument, KnowledgeMention

NEW = {"EMBEDDING_PROVIDER": "ollama", "OLLAMA_EMBED_MODEL": "granite-embedding:278m"}
URL = "/api/knowledge/reindex/"


class Reply:
    def __init__(self, vectors): self.vectors = vectors
    def raise_for_status(self): pass
    def json(self): return {"embeddings": self.vectors}


class LongTextTests(SimpleTestCase):
    def test_default_model(self):
        with patch.dict(os.environ):
            os.environ.pop("OLLAMA_EMBED_MODEL", None)
            os.environ["EMBEDDING_PROVIDER"] = "ollama"
            self.assertEqual(embeddings.config(), ("ollama", "granite-embedding:278m"))

    def test_windows_keep_every_character_within_the_limit(self):
        for text in ("港" * 1000, "word " * 400, "a" * 1500, "日本語 and English 混在 " * 80):
            parts = embeddings.windows(text, 512)
            self.assertEqual("".join("".join(parts).split()), "".join(text.split()))
            self.assertTrue(all(embeddings.token_estimate(p) <= 512 for p in parts))
        self.assertEqual(embeddings.windows("short", 512), ["short"])

    @patch.dict(os.environ, NEW)
    def test_end_of_a_long_chinese_chunk_changes_its_vector(self):
        seen = []

        def post(url, json, **kwargs):
            seen.extend(json["input"])
            return Reply([[1.0, 0.0] if "尾" not in t else [0.0, 1.0] for t in json["input"]])
        with patch("knowledge.embeddings.requests.post", side_effect=post):
            short, long = embeddings.embed(["港口", "港" * 900 + "尾"])
        self.assertEqual(short, [1.0, 0.0])
        self.assertGreater(long[1], 0)
        self.assertAlmostEqual(math.hypot(*long), 1)
        self.assertTrue(all(embeddings.token_estimate(t) <= 512 for t in seen))

    @patch.dict(os.environ, {**NEW, "OLLAMA_EMBED_MODEL": "nomic-embed-text"})
    def test_previous_model_requests_are_unchanged(self):
        with patch("knowledge.embeddings.requests.post", return_value=Reply([[1.0, 0.0]])) as post:
            embeddings.embed(["港" * 1000])
        self.assertEqual(post.call_args.kwargs["json"]["input"], ["港" * 1000])


@patch.dict(os.environ, NEW)
class ReindexTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(user=TokenUser({"sub": "a"}))
        self.embed = patch("knowledge.reindex.embed", side_effect=lambda t: [[0.0, 1.0]] * len(t)).start()
        self.addCleanup(patch.stopall)

    def document(self, owner="a", model="nomic-embed-text", chunks=3, status="ready"):
        doc = KnowledgeDocument.objects.create(owner_sub=owner, filename="f.txt", byte_size=1, status=status,
                                               embedding_provider="ollama", embedding_model=model, chunk_count=chunks)
        KnowledgeChunk.objects.bulk_create([
            KnowledgeChunk(document=doc, index=i, text=f"text {i}", embedding=[1.0, 0.0, 0.0]) for i in range(chunks)])
        return doc

    def test_replaces_vectors_and_keeps_chunks_and_graph(self):
        doc = self.document(chunks=30)
        before = list(doc.chunks.order_by("index").values_list("pk", "text"))
        KnowledgeMention.objects.create(document=doc, chunk_id=before[0][0], key="k", label="K", kind="code")
        self.assertEqual(reindex.reindex_next("a"), doc.pk)
        doc.refresh_from_db()
        self.assertEqual(doc.embedding_model, "granite-embedding:278m")
        self.assertEqual(list(doc.chunks.order_by("index").values_list("pk", "text")), before)
        self.assertEqual({len(c.embedding) for c in doc.chunks.all()}, {2})
        self.assertEqual(doc.mentions.count(), 1)
        self.assertIsNone(reindex.reindex_next("a"))

    def test_failure_leaves_the_old_index_working(self):
        doc = self.document(chunks=30)
        self.embed.side_effect = [[[0.0, 1.0]] * 12, ValidationError("down")]
        with self.assertRaises(ValidationError):
            reindex.reindex_next("a")
        doc.refresh_from_db()
        self.assertEqual((doc.status, doc.embedding_model), ("ready", "nomic-embed-text"))
        self.assertEqual({len(c.embedding) for c in doc.chunks.all()}, {3})

    def test_only_outdated_ready_documents_of_the_owner(self):
        self.document(owner="b"); self.document(model="granite-embedding:278m"); self.document(status="failed")
        self.assertEqual(reindex.outdated("a").count(), 0)
        self.assertIsNone(reindex.reindex_next("a"))
        self.embed.assert_not_called()

    def test_api_updates_one_document_per_request(self):
        self.document(); self.document(); self.document(owner="b")
        self.assertEqual(self.client.get(URL).data, {"model": "granite-embedding:278m", "outdated": 2})
        self.assertEqual(self.client.post(URL).data["outdated"], 1)
        self.assertEqual(self.client.post(URL).data["outdated"], 0)
        self.assertEqual(reindex.outdated("b").count(), 1)
        self.embed.side_effect = ValidationError("down")
        self.document()
        self.assertEqual(self.client.post(URL).status_code, 503)

    def test_route_policy_and_authentication(self):
        self.assertEqual(ROUTES["api/knowledge/reindex/"]["methods"], {"GET": "knowledge.read", "POST": "knowledge.write"})
        self.assertIn(APIClient().get(URL).status_code, (401, 403))

    def test_command_covers_every_owner_and_reports_failures(self):
        self.document(); self.document(owner="b")
        out = StringIO()
        call_command("reindex_embeddings", dry_run=True, stdout=out)
        self.assertIn("2 documents", out.getvalue())
        self.embed.assert_not_called()
        call_command("reindex_embeddings", stdout=out)
        self.assertEqual(reindex.outdated().count(), 0)
