from django.db import models
class ConversationFolder(models.Model):
    owner_sub = models.CharField(max_length=120, db_index=True)
    name = models.CharField(max_length=80)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner_sub', 'name'], name='chat_folder_owner_name_uniq')]


class Conversation(models.Model):
    folder = models.ForeignKey(ConversationFolder, null=True, blank=True, on_delete=models.SET_NULL, related_name='conversations')
    pinned = models.BooleanField(default=False)
    archived = models.BooleanField(default=False)
    owner_sub = models.CharField(max_length=120, db_index=True)
    title = models.CharField(max_length=160)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['owner_sub', '-updated_at'], name='conv_owner_updated_idx'),
        ]


class ChatMessage(models.Model):
    conversation = models.ForeignKey(Conversation,on_delete=models.CASCADE,related_name='messages')
    role = models.CharField(max_length=12,choices=[('user','User'),('assistant','Assistant')])
    content = models.TextField()
    sources = models.JSONField(default=list,blank=True)
    model = models.CharField(max_length=120,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=['id']

# Phase 6: original bytes in persistent private MEDIA_ROOT, metadata in PostgreSQL.
class SavedAttachment(models.Model):
    owner_sub = models.CharField(max_length=120, db_index=True)
    filename = models.CharField(max_length=150)
    sha256 = models.CharField(max_length=64)
    byte_size = models.PositiveIntegerField()
    content = models.FileField(upload_to='chat_private/')
    extracted_text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner_sub', 'sha256'], name='chat_saved_attachment_owner_hash_uniq')]
        ordering = ['-created_at']


class ConversationSummary(models.Model):
    conversation = models.OneToOneField(Conversation, related_name='memory_summary', on_delete=models.CASCADE)
    content = models.TextField(default='')
    through_message_id = models.BigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)


class UserMemory(models.Model):
    owner_sub = models.CharField(max_length=120, db_index=True)
    content = models.TextField(max_length=1200)
    # Raised by every edit, so two people editing at once cannot silently overwrite each other.
    version = models.PositiveIntegerField(default=1)
    source = models.CharField(max_length=10, default='manual')  # manual, auto or research
    # Empty means every conversation; otherwise it disappears with that conversation.
    conversation = models.ForeignKey(Conversation, null=True, blank=True, on_delete=models.CASCADE, related_name='memories')
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']


class MemoryPreference(models.Model):
    """A private, persisted per-user choice; defaults to manual (opt-in)."""
    owner_sub = models.CharField(max_length=120, unique=True)
    mode = models.CharField(max_length=8, default='manual', choices=[('manual','Manual'),('auto','Auto')])
    updated_at = models.DateTimeField(auto_now=True)


# Durable agent models are registered under the existing chat app.
from .durable_models import AgentRun, AgentEvent, AgentApproval
