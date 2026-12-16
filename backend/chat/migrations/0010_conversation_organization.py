from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('chat', '0009_agent_and_conversation_indexes')]
    operations = [
        migrations.CreateModel(name='ConversationFolder', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('owner_sub', models.CharField(db_index=True, max_length=120)),
            ('name', models.CharField(max_length=80)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
        ]),
        migrations.AddConstraint(model_name='conversationfolder', constraint=models.UniqueConstraint(fields=('owner_sub', 'name'), name='chat_folder_owner_name_uniq')),
        migrations.AddField(model_name='conversation', name='folder', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='conversations', to='chat.conversationfolder')),
        migrations.AddField(model_name='conversation', name='pinned', field=models.BooleanField(default=False)),
        migrations.AddField(model_name='conversation', name='archived', field=models.BooleanField(default=False)),
    ]
