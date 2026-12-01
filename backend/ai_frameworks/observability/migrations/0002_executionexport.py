from django.db import migrations, models
import django.db.models.deletion


def copy_legacy(apps, schema_editor):
    Execution = apps.get_model("observability", "Execution")
    Export = apps.get_model("observability", "ExecutionExport")
    alias = schema_editor.connection.alias
    rows = Execution.objects.using(alias).exclude(export_state="local", attempted_at__isnull=True, trace_id="")
    for row in rows.iterator():
        Export.objects.using(alias).create(execution_id=row.pk, provider="langsmith",
            export_state=row.export_state if row.export_state != "local" else "pending",
            trace_id=row.trace_id, attempted_at=row.attempted_at)


class Migration(migrations.Migration):
    dependencies = [("observability", "0001_initial")]
    operations = [
        migrations.CreateModel(name="ExecutionExport", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("execution", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="exports", to="observability.execution")),
            ("provider", models.CharField(max_length=12, choices=[("langsmith", "LangSmith"), ("langfuse", "Langfuse")])),
            ("export_state", models.CharField(max_length=12, default="pending")),
            ("trace_id", models.CharField(max_length=36, blank=True)),
            ("attempted_at", models.DateTimeField(null=True, db_index=True)),
        ], options={"constraints": [models.UniqueConstraint(fields=("execution", "provider"), name="unique_execution_export_provider")],
                    "indexes": [models.Index(fields=["provider", "attempted_at"], name="obs_export_provider_time_idx")]}),
        migrations.RunPython(copy_legacy),
    ]
