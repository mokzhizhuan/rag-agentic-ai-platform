from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('enterprise_workflows', '0002_framework_execution_binding')]
    operations = [migrations.AddField(model_name='workflowrun', name='tool_results', field=models.JSONField(default=list))]
