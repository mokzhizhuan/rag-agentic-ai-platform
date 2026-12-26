"""Operator command: check roles before enforcing them, or end one person's access at once."""
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Max
from django.utils import timezone

from ...access import enforcing, max_age, revoke
from ...models import AccessGrant
from ...rbac_policy import ROLES, capabilities


class Command(BaseCommand):
    help = "Show how many people can work and how many lack a role (no names), or --revoke one subject ID."

    def add_arguments(self, parser):
        parser.add_argument("--revoke", metavar="SUBJECT", help="The person's ID from the identity server. Remove the roles or the account there too")

        parser.add_argument("--forget-all", action="store_true", help="After restoring a backup: forget all stored roles. Everyone's next sign-in stores them again")

    def handle(self, **options):
        if options["forget_all"]:
            return self.stdout.write(f"Forgot the stored roles of {AccessGrant.objects.all().delete()[0]} people. Background work waits for their next sign-in.")
        if options["revoke"]:
            if not options["revoke"].strip() or len(options["revoke"]) > 120:
                raise CommandError("Give the subject ID from the identity server.")
            revoke(options["revoke"])
            self.stdout.write("Access ended. Remove the roles or the account at the identity server too, or a new sign-in restores it.")
            return
        grants = list(AccessGrant.objects.all())
        fresh = [g for g in grants if not g.revoked_at and g.confirmed_at >= timezone.now() - max_age()]
        self.stdout.write(f"Roles are {'enforced' if enforcing() else 'only logged (isolated development)'}.")
        for role in ROLES:
            self.stdout.write(f"  {role}: {sum(role in g.roles for g in fresh)}")
        self.stdout.write(f"  signed in without a usable role: {sum(not capabilities(g.roles) for g in fresh)}")
        self.stdout.write(f"  revoked: {sum(bool(g.revoked_at) for g in grants)}, not seen for {max_age().days} days: {len(grants) - len(fresh) - sum(bool(g.revoked_at) for g in grants)}")
        latest = AccessGrant.objects.filter(roles__contains="rag-admin", revoked_at=None).aggregate(at=Max("confirmed_at"))["at"]
        if not latest:
            raise CommandError("No administrator has signed in yet. Give one person the role rag-admin and let them sign in before you rely on enforcement.")
        self.stdout.write("  An administrator can sign in.")
