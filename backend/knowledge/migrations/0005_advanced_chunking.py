from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('knowledge', '0004_alter_knowledgedocument_ingestion_engine')]
    operations = [
        migrations.AddField(model_name='knowledgedocument', name='chunking_strategy',
                            field=models.CharField(default='standard', max_length=20)),
        migrations.AddField(model_name='knowledgechunk', name='chunk_metadata',
                            field=models.JSONField(blank=True, default=dict)),
    ]
