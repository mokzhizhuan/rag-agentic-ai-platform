import os
from unittest.mock import patch

from django.core.management.base import BaseCommand, CommandError

from ...benchmark_cases import DOCS, evaluate
from ...models import KnowledgeDocument
from ...retrieval import retrieve_passages


class Command(BaseCommand):
    help = "Compare scoped passage retrieval for an isolated fixture owner."

    def add_arguments(self, parser):
        parser.add_argument("--owner", required=True)

    def handle(self, owner, **options):
        docs = list(KnowledgeDocument.objects.filter(
            owner_sub=owner, status="ready", filename__in=list(DOCS)
        ).values_list("filename", "pk"))
        if len(docs) != len(DOCS) or set(dict(docs)) != set(DOCS):
            raise CommandError("Expected exactly one ready document per fixture filename.")

        def search(question, mode, cross):
            ids = [pk for name, pk in docs if not cross or name.startswith("bench-en-")]
            with patch.dict(os.environ, RAG_TOP_K="2", RAG_MIN_SIMILARITY="0.15",
                            RAG_PASSAGE_MMR=str(int(mode == "mmr"))):
                hits = retrieve_passages(question, owner, document_ids=ids)
            return [hit["filename"] for hit in hits]

        self.stdout.write(evaluate(search))
