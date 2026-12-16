from uuid import uuid4
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [('chat','0007_agentrun_mode')]
    operations = [
        migrations.AlterField(model_name='agentrun', name='status', field=models.CharField(max_length=24, default='queued', db_index=True)),
        migrations.AddField(model_name='agentrun', name='approval_policy', field=models.CharField(max_length=16, default='automatic', choices=[('automatic','Automatic'),('manual','Manual')])),
        migrations.CreateModel(name='AgentApproval', fields=[
            ('id', models.UUIDField(primary_key=True, default=uuid4, editable=False, serialize=False)),
            ('tool', models.CharField(max_length=32)),
            ('arguments', models.JSONField(default=dict)),
            ('checkpoint_digest', models.CharField(max_length=64)),
            ('transport', models.CharField(max_length=8)),
            ('status', models.CharField(max_length=16, default='pending')),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('expires_at', models.DateTimeField()),
            ('decided_at', models.DateTimeField(null=True)),
            ('consumed_at', models.DateTimeField(null=True)),
            ('run', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='approvals', to='chat.agentrun')),
        ], options={'constraints':[models.UniqueConstraint(fields=['run'], condition=models.Q(status__in=['pending','approved']), name='agent_one_open_approval')]}),
    ]
