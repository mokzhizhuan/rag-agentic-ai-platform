from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('enterprise_workflows','0003_workflowrun_tool_results'),('artifacts','0006_generation_job_indexes')]
    operations = [migrations.CreateModel(
        name='WorkflowArtifact',
        fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('format',models.CharField(max_length=12)),
            ('source_digest',models.CharField(max_length=64)),
            ('payload',models.BinaryField(null=True,blank=True,editable=False)),
            ('sha256',models.CharField(max_length=64,blank=True)),
            ('byte_size',models.PositiveIntegerField(default=0)),
            ('run',models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,related_name='workflow_artifact',to='enterprise_workflows.workflowrun')),
            ('job',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,related_name='workflow_artifact',to='artifacts.generationjob')),
        ],
    )]
