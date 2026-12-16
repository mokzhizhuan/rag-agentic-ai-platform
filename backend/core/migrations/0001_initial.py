from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name='QuotaCounter',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('owner_key', models.CharField(max_length=64)),
                ('scope', models.CharField(max_length=32)),
                ('window_start', models.BigIntegerField()),
                ('hits', models.PositiveIntegerField()),
                ('updated_at', models.DateTimeField(db_index=True)),
            ],
            options={'db_table': 'core_quota_counter', 'constraints': [models.UniqueConstraint(fields=('owner_key', 'scope'), name='quota_owner_scope_unique')]},
        ),
    ]
