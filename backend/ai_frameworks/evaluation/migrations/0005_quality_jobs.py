from uuid import uuid4
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('evaluation', '0004_add_retrieval_metadata')]
    operations = [
        migrations.CreateModel(name='QualityDataset', fields=[
            ('id', models.UUIDField(default=uuid4, editable=False, primary_key=True, serialize=False)),
            ('owner_sub', models.CharField(db_index=True, max_length=120)),
            ('series_id', models.UUIDField(default=uuid4, editable=False)),
            ('number', models.PositiveIntegerField(default=1)),
            ('name', models.CharField(max_length=100)),
            ('cases', models.JSONField()), ('digest', models.CharField(max_length=64)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
        ], options={'constraints': [models.UniqueConstraint(fields=('owner_sub','series_id','number'), name='quality_dataset_version_unique')]}),
        migrations.CreateModel(name='QualityJob', fields=[
            ('id', models.UUIDField(default=uuid4, editable=False, primary_key=True, serialize=False)),
            ('owner_sub', models.CharField(db_index=True, max_length=120)),
            ('request_id', models.UUIDField()), ('configuration', models.JSONField()),
            ('status', models.CharField(db_index=True, default='queued', max_length=24)),
            ('cursor', models.PositiveIntegerField(default=0)),
            ('cancel_requested', models.BooleanField(default=False)),
            ('results', models.JSONField(default=list)), ('gate', models.JSONField(default=dict)),
            ('error_code', models.CharField(blank=True, max_length=40)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('updated_at', models.DateTimeField(auto_now=True)), ('finished_at', models.DateTimeField(null=True)),
            ('dataset', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='quality_jobs', to='evaluation.qualitydataset')),
            ('baseline', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='candidates', to='evaluation.qualityjob')),
        ], options={'constraints': [models.UniqueConstraint(fields=('owner_sub','request_id'), name='quality_job_request_unique')],
                    'indexes': [models.Index(fields=['status','created_at'], name='quality_job_status_idx'), models.Index(fields=['owner_sub','-created_at'], name='quality_job_owner_idx')]}),
    ]
