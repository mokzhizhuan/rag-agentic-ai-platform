import os
from unittest.mock import patch

from django.core.management.base import BaseCommand, CommandError

from ...benchmark_cases import DOCS
from ...benchmark_suite import report
from ...advanced_search import search as hybrid_search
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

        def compare(question, cross):
            ids = [pk for name, pk in docs if not cross or name.startswith("bench-en-")]
            groups = hybrid_search(question, owner, document_ids=ids)
            result = {k: [hit["filename"] for hit in hits] for k, hits in groups.items()}
            for mode in ("baseline", "mmr"):
                with patch.dict(os.environ, RAG_TOP_K="2", RAG_MIN_SIMILARITY="0.15",
                                RAG_PASSAGE_MMR=str(int(mode == "mmr"))):
                    hits = retrieve_passages(question, owner, document_ids=ids)
                result[mode] = [hit["filename"] for hit in hits]
            return result

        self.stdout.write(report(compare, "Django scoped retrieval"))
