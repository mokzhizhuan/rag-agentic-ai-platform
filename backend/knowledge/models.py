from django.db import models
from pgvector.django import VectorField

class KnowledgeDocument(models.Model):
    owner_sub = models.CharField(max_length=120, db_index=True)
    filename = models.CharField(max_length=255)
    file = models.FileField(upload_to='knowledge/%Y/%m/%d/')
    byte_size = models.PositiveBigIntegerField()
    status = models.CharField(max_length=20, default='processing', db_index=True)
    error = models.TextField(blank=True)
    chunk_count = models.PositiveIntegerField(default=0)
    embedding_provider = models.CharField(max_length=20, blank=True)
    embedding_model = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    chunking_strategy = models.CharField(max_length=20, default="standard")
    ingestion_engine = models.CharField(
        max_length=20,
        choices=[
            ("custom", "Custom Python"),
            ("langchain", "LangChain"),
            ("llamaindex", "LlamaIndex"),
        ],
        default="custom",
    )

    class Meta:
        indexes = [
            models.Index(fields=['owner_sub', 'status', 'embedding_provider', 'embedding_model'], name='kb_owner_status_model_idx'),
            models.Index(fields=['owner_sub', '-created_at'], name='kb_owner_created_idx'),
        ]


class KnowledgeChunk(models.Model):
    document = models.ForeignKey(KnowledgeDocument, related_name='chunks', on_delete=models.CASCADE)
    index = models.PositiveIntegerField()
    page = models.PositiveIntegerField(null=True, blank=True)
    text = models.TextField()
    chunk_metadata = models.JSONField(default=dict, blank=True)
    embedding = VectorField()  # variable dimensions: provider models may differ
    class Meta:
        constraints = [models.UniqueConstraint(fields=['document','index'], name='unique_document_chunk')]
