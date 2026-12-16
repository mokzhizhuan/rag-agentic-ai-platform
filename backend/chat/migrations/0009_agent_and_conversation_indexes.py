from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('chat', '0008_agent_approval')]
    replaces = [('chat', '0009_phase13_indexes')]
    operations = [
        migrations.AddIndex(model_name='agentrun', index=models.Index(fields=['status', 'created_at'], name='agent_status_created_idx')),
        migrations.AddIndex(model_name='agentrun', index=models.Index(fields=['owner_sub', 'status'], name='agent_owner_status_idx')),
        migrations.AddIndex(model_name='agentrun', index=models.Index(fields=['owner_sub', '-created_at'], name='agent_owner_created_idx')),
        migrations.AddIndex(model_name='conversation', index=models.Index(fields=['owner_sub', '-updated_at'], name='conv_owner_updated_idx')),
    ]
