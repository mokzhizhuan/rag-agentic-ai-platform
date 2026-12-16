from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('knowledge', '0005_advanced_chunking')]
    replaces = [('knowledge', '0006_phase13_indexes')]
    operations = [
        migrations.AddIndex(model_name='knowledgedocument', index=models.Index(fields=['owner_sub', 'status', 'embedding_provider', 'embedding_model'], name='kb_owner_status_model_idx')),
        migrations.AddIndex(model_name='knowledgedocument', index=models.Index(fields=['owner_sub', '-created_at'], name='kb_owner_created_idx')),
    ]
