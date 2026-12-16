from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('artifacts', '0005_restore_generation_jobs')]
    replaces = [('artifacts', '0006_phase13_indexes')]
    operations = [
        migrations.AddIndex(model_name='generationjob', index=models.Index(fields=['status', 'cancel_requested', 'id'], name='gen_queue_claim_idx')),
        migrations.AddIndex(model_name='generationjob', index=models.Index(fields=['owner_sub', 'status'], name='gen_owner_status_idx')),
        migrations.AddIndex(model_name='generationjob', index=models.Index(fields=['owner_sub', '-created_at'], name='gen_owner_created_idx')),
    ]
