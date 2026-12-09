"""Synthetic database tests for unified execution authorization."""

from unittest.mock import patch

from django.test import TestCase

from knowledge.models import KnowledgeDocument, KnowledgeChunk

from ai_frameworks.unified.contracts import (
    ExecutionRequest,
    EvidenceReference,
)
from ai_frameworks.unified import service


class UnifiedDatabaseTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.a = KnowledgeDocument.objects.create(
            owner_sub="phase16-owner-a",
            filename="phase16-a.txt",
            file="synthetic/phase16-a.txt",
            byte_size=30,
            chunk_count=1,
            status="ready",
            embedding_provider="ollama",
            embedding_model="nomic-embed-text",
        )

        cls.b = KnowledgeDocument.objects.create(
            owner_sub="phase16-owner-b",
            filename="phase16-b.txt",
            file="synthetic/phase16-b.txt",
            byte_size=30,
            chunk_count=0,
            status="ready",
            embedding_provider="ollama",
            embedding_model="nomic-embed-text",
        )

        cls.chunk = KnowledgeChunk.objects.create(
            document=cls.a,
            index=0,
            text="Project Bluebird uses Keycloak.",
            embedding=[0.01] * 768,
        )

    def request(self, ids=None):

        return ExecutionRequest(
            owner_sub="phase16-owner-a",
            question="Which service does Project Bluebird use?",
            engine="custom",
            document_ids=ids or (self.a.pk,),
        )

    def config(self):

        return {
            "embedding_model": "nomic-embed-text",
            "generation_model": "llama3.2",
        }

    def test_authorized_document_scope(self):

        service.authorize_scope(
            self.request(), self.config()
        )

    def test_foreign_document_scope_rejected(self):

        with self.assertRaises(ValueError):

            service.authorize_scope(
                self.request((self.b.pk,)),
                self.config(),
            )

    def test_mixed_owner_scope_rejected(self):

        with self.assertRaises(ValueError):

            service.authorize_scope(
                self.request((self.a.pk, self.b.pk)),
                self.config(),
            )

    def test_wrong_embedding_model_rejected(self):

        with self.assertRaises(ValueError):

            service.authorize_scope(
                self.request(),
                {"embedding_model": "different-model"},
            )

    def test_current_evidence_authorized(self):

        service.authorize_evidence(
            self.request(),
            [EvidenceReference(self.a.pk, 0)],
            self.config(),
            ["Project Bluebird uses Keycloak."],
        )

    def test_modified_context_rejected(self):

        with self.assertRaises(ValueError):

            service.authorize_evidence(
                self.request(),
                [EvidenceReference(self.a.pk, 0)],
                self.config(),
                ["Project Bluebird uses Auth0."],
            )

    def test_deleted_evidence_rejected(self):

        self.chunk.delete()

        with self.assertRaises(KnowledgeChunk.DoesNotExist):

            service.authorize_evidence(
                self.request(),
                [EvidenceReference(self.a.pk, 0)],
                self.config(),
                ["Project Bluebird uses Keycloak."],
            )

    def test_foreign_scope_never_dispatches(self):

        with patch.object(
            service, "local_configuration",
            return_value=self.config(),
        ), patch.object(service, "get_adapter") as dispatch:

            result = service.execute(
                self.request((self.b.pk,))
            )

        self.assertEqual(result.error_code, "scope_unavailable")
        dispatch.assert_not_called()
