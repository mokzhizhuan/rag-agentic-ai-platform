import json
from django.core.management.base import BaseCommand, CommandError
from ...evidence_graph import retrieve_graph
from ...retrieval import RetrievalError


class Command(BaseCommand):
    help = "Inspect scoped graph evidence for a trusted local test owner."

    def add_arguments(self, parser):
        parser.add_argument("--owner", required=True)
        parser.add_argument("--documents", nargs="+", type=int, required=True)
        parser.add_argument("--question", required=True)
        parser.add_argument("--entity", action="append", default=[])

    def handle(self, **options):
        try:
            result = retrieve_graph(options["question"], options["owner"],
                                    document_ids=options["documents"],
                                    entities=options["entity"])
        except (ValueError, RetrievalError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
