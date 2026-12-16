from uuid import uuid4
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [('chat','0005_memory_preference')]
    operations = [
        migrations.CreateModel(name='AgentRun', fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid4,editable=False,serialize=False)),
            ('owner_sub',models.CharField(max_length=120,db_index=True)),
            ('request_id',models.UUIDField()),
            ('objective',models.CharField(max_length=1500)),
            ('status',models.CharField(max_length=16,default='queued',db_index=True)),
            ('cancel_requested',models.BooleanField(default=False)),
            ('checkpoint',models.JSONField(default=dict)),
            ('next_node',models.CharField(max_length=32,default='initialize')),
            ('in_flight',models.BooleanField(default=False)),
            ('answer',models.TextField(blank=True)),
            ('sources',models.JSONField(default=list)),
            ('error_code',models.CharField(max_length=40,blank=True)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('updated_at',models.DateTimeField(auto_now=True)),
            ('finished_at',models.DateTimeField(null=True)),
        ], options={'constraints':[models.UniqueConstraint(fields=['owner_sub','request_id'],name='agent_run_owner_request_uniq')]}),
        migrations.CreateModel(name='AgentEvent', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('sequence',models.PositiveIntegerField()),
            ('payload',models.JSONField(default=dict)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('run',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name='events',to='chat.agentrun')),
        ], options={'ordering':['sequence'],'constraints':[models.UniqueConstraint(fields=['run','sequence'],name='agent_event_sequence_uniq')]}),
    ]
