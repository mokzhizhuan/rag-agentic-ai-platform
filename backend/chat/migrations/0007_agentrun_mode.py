from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies=[('chat','0006_durable_agent')]
    operations=[migrations.AddField(model_name='agentrun',name='mode',field=models.CharField(max_length=16,default='single',choices=[('single','Single'),('multi','Multi')]))]
