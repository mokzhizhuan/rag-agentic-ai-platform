import uuid
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(name='Workflow', fields=[
            ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
            ('owner_sub', models.CharField(max_length=120, db_index=True)),
            ('name', models.CharField(max_length=100)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
        ]),
        migrations.CreateModel(name='WorkflowVersion', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('number', models.PositiveIntegerField()), ('definition', models.JSONField()),
            ('published', models.BooleanField(default=False)), ('created_at', models.DateTimeField(auto_now_add=True)),
            ('workflow', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='versions', to='enterprise_workflows.workflow')),
        ], options={'constraints': [models.UniqueConstraint(fields=('workflow', 'number'), name='workflow_version_unique')]}),
        migrations.CreateModel(name='WorkflowRun', fields=[
            ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
            ('owner_sub', models.CharField(max_length=120, db_index=True)), ('request_id', models.UUIDField()),
            ('definition', models.JSONField()), ('inputs', models.JSONField()),
            ('status', models.CharField(max_length=24, default='queued', db_index=True)),
            ('cursor', models.PositiveIntegerField(default=0)), ('cancel_requested', models.BooleanField(default=False)),
            ('evidence', models.JSONField(default=list)), ('answer', models.TextField(blank=True)),
            ('evaluation', models.JSONField(default=dict)), ('events', models.JSONField(default=list)),
            ('approval', models.JSONField(default=dict)), ('error_code', models.CharField(max_length=40, blank=True)),
            ('created_at', models.DateTimeField(auto_now_add=True)), ('updated_at', models.DateTimeField(auto_now=True)),
            ('finished_at', models.DateTimeField(null=True)),
            ('version', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='runs', to='enterprise_workflows.workflowversion')),
        ], options={'constraints': [models.UniqueConstraint(fields=('owner_sub', 'request_id'), name='workflow_owner_request_unique')], 'indexes': [models.Index(fields=['status', 'created_at'], name='workflow_status_created_idx'), models.Index(fields=['owner_sub', '-created_at'], name='workflow_owner_created_idx')]}),
    ]
