from django.core.management.base import BaseCommand

from ...graph_store import ensure_index


class Command(BaseCommand):
    help = "Build missing knowledge graph entries for one owner's ready documents"

    def add_arguments(self, parser):
        parser.add_argument("--owner", required=True)

    def handle(self, owner, **options):
        self.stdout.write(f"Indexed {ensure_index(owner)} documents")
