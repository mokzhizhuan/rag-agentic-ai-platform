from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import ValidationError

from knowledge.embeddings import config
from knowledge.reindex import outdated, reindex_next


class Command(BaseCommand):
    help = "Update every document to the configured embedding model. Safe to stop and run again."

    def add_arguments(self, parser):
        parser.add_argument("--owner", help="Only this user's documents")
        parser.add_argument("--dry-run", action="store_true", help="Count documents without changing them")

    def handle(self, *args, **options):
        total, done, failed, last = outdated(options["owner"]).count(), 0, 0, 0
        self.stdout.write(f"{total} documents need {config()[1]}")
        while not options["dry_run"]:
            pending = outdated(options["owner"]).filter(pk__gt=last).order_by("pk").values_list("pk", flat=True).first()
            if pending is None:
                break
            try:
                reindex_next(options["owner"], after=last)
                done += 1
            except ValidationError:
                failed += 1
                self.stderr.write(f"Document {pending} failed and keeps its previous index")
                if failed == 3 and not done:
                    raise CommandError("Embedding is unavailable. Run: ollama pull " + config()[1])
            last = pending
            self.stdout.write(f"{done + failed}/{total}")
        if failed:
            raise CommandError(f"{failed} documents were not updated. Run the command again.")
