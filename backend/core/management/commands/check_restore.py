"""Read-only check of a restored database, before anyone signs in."""
import json

from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.models import F, FileField

UNFINISHED = {"queued", "running", "processing", "waiting_approval", "awaiting_approval", "approved"}


def owned():
    return [m for m in apps.get_models() if m._meta.managed and any(f.name == "owner_sub" for f in m._meta.fields)]


def report():
    """Counts and record types only. Never names, text or owners."""
    from knowledge import governance
    from knowledge.models import AiAuditEvent
    executor = MigrationExecutor(connection)
    result = dict(missing_migrations=len(executor.migration_plan(executor.loader.graph.leaf_nodes())),
                  mixed_owners={}, without_owner={}, missing_files={}, unfinished_work={}, broken_audit_chains=0, people=set(), records={})
    if result["missing_migrations"]:
        return dict(result, people=0)  # The tables may not match the code yet.
    for model in owned():
        name, rows = model._meta.label, model.objects.all()
        result["records"][name] = rows.count()
        result["people"].update(rows.values_list("owner_sub", flat=True).distinct())
        if blank := rows.filter(owner_sub="").count():
            result["without_owner"][name] = blank
        for field in model._meta.fields:
            if field.is_relation and any(f.name == "owner_sub" for f in field.related_model._meta.fields):
                wrong = rows.filter(**{field.name + "__isnull": False}).exclude(**{field.name + "__owner_sub": F("owner_sub")}).count()
                if wrong:
                    result["mixed_owners"][f"{name}.{field.name}"] = wrong
        if any(f.name == "status" for f in model._meta.fields):
            if waiting := rows.filter(status__in=UNFINISHED).count():
                result["unfinished_work"][name] = waiting
    # Copies from connected sources belong to whoever made the connection.
    from connectors.models import SourceItem, SyncRun
    if wrong := SourceItem.objects.exclude(document=None).exclude(document__owner_sub=F("connection__owner_sub")).count():
        result["mixed_owners"]["connectors.SourceItem.document"] = wrong
    if waiting := SyncRun.objects.filter(status__in=UNFINISHED).count():
        result["unfinished_work"]["connectors.SyncRun"] = waiting
    from core.models import AccessGrant
    result["stored_roles"] = AccessGrant.objects.exclude(roles=[]).count()
    for model in apps.get_models():
        for field in model._meta.fields:
            if isinstance(field, FileField):
                lost = sum(not field.storage.exists(path) for path in model.objects.exclude(**{field.name: ""}).values_list(field.name, flat=True).iterator())
                if lost:
                    result["missing_files"][f"{model._meta.label}.{field.name}"] = lost
    result["broken_audit_chains"] = sum(not governance.verify(owner)["valid"]
                                        for owner in AiAuditEvent.objects.values_list("owner_sub", flat=True).distinct())
    result["people"] = len(result["people"])
    return result


class Command(BaseCommand):
    help = "Check owners, private files, audit history and unfinished work after restoring a backup. Changes nothing."

    def handle(self, **options):
        result = report()
        self.stdout.write(json.dumps(result, indent=2))
        failed = [k for k in ("missing_migrations", "mixed_owners", "without_owner", "missing_files", "broken_audit_chains") if result[k]]
        if failed:
            raise CommandError("Do not open this system yet: " + ", ".join(failed))
        if result["stored_roles"]:
            self.stderr.write("The backup holds roles from before. Run \"manage.py access --forget-all\", so a role removed since then cannot start work.")
        if result["unfinished_work"]:
            self.stderr.write("Unfinished work was restored. Start the worker only after an operator has decided what to do with it.")
