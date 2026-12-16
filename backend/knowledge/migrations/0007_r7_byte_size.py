from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('knowledge', '0006_document_lookup_indexes')]
    operations = [
        migrations.AlterField(
            model_name='knowledgedocument',
            name='byte_size',
            field=models.PositiveBigIntegerField(),
        ),
    ]
