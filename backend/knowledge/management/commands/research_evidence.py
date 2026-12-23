import json
from django.core.management.base import BaseCommand, CommandError
from ...research_agent import run
from ...retrieval import RetrievalError


class Command(BaseCommand):
    help = "Trusted local research demo. Output can contain private document excerpts."

    def add_arguments(self, parser):
        parser.add_argument("--owner", required=True)
        parser.add_argument("--documents", type=int, nargs="+", required=True)
        parser.add_argument("--question", required=True)
        parser.add_argument("--conversation", type=int)
        parser.add_argument("--recall", action="store_true")
        parser.add_argument("--save-note")

    def handle(self, **opts):
        try:
            data = run(opts["question"], opts["owner"], document_ids=opts["documents"],
                       conversation_id=opts["conversation"], recall=opts["recall"],
                       save_note=opts["save_note"])
        except (ValueError, RetrievalError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(data, ensure_ascii=False, indent=2))
