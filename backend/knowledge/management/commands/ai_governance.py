from django.core.management.base import BaseCommand, CommandError

from ... import ai_observability, governance


class Command(BaseCommand):
    help = "Verify the AI audit chain or apply retention to AI history"

    def add_arguments(self, parser):
        actions = parser.add_subparsers(dest="action", required=True)
        verify = actions.add_parser("verify")
        verify.add_argument("--owner", required=True)
        verify.add_argument("--anchor", help="A code printed by an earlier check and kept outside this server")
        purge = actions.add_parser("purge")
        purge.add_argument("--run-days", type=int, default=90)
        purge.add_argument("--audit-days", type=int, default=365)

    def handle(self, action, **options):
        if action == "verify":
            result = governance.verify(options["owner"], options["anchor"])
            if not result["valid"]:
                raise CommandError(f"Audit chain is broken at event {result['broken_at']}" if result["broken_at"]
                                   else "The anchored event is gone. Newer events were removed, or retention deleted it.")
            self.stdout.write(f"{result['events']} events verified. Newest: {result['newest'] or 'none'}")
            return
        if min(options["run_days"], options["audit_days"]) < 1:
            raise CommandError("Retention must be at least one day")
        self.stdout.write(f"Deleted {ai_observability.purge(options['run_days'])} runs and "
                          f"{governance.purge(options['audit_days'])} audit events")
