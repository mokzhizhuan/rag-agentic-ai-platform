from django.db import models
from core.operational_log import trace_id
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


class KnowledgeGraphIndex(models.Model):
    """Marks a document whose entities were extracted by a given version."""
    document = models.OneToOneField(KnowledgeDocument, related_name='graph_index', on_delete=models.CASCADE)
    version = models.PositiveSmallIntegerField()
    indexed_at = models.DateTimeField(auto_now=True)


class KnowledgeMention(models.Model):
    """One entity in one chunk. Ownership is always resolved through the document.

    There is no separate entity table, so deleting a document leaves no
    extracted names behind.
    """
    document = models.ForeignKey(KnowledgeDocument, related_name='mentions', on_delete=models.CASCADE)
    chunk = models.ForeignKey(KnowledgeChunk, related_name='mentions', on_delete=models.CASCADE)
    key = models.CharField(max_length=120)
    label = models.CharField(max_length=120)
    kind = models.CharField(max_length=10)
    # First position in the original chunk text; empty when it cannot be mapped back.
    start = models.PositiveIntegerField(null=True)
    end = models.PositiveIntegerField(null=True)
    # Key of the other name, only when this chunk itself writes "Name (Other name)".
    alias_of = models.CharField(max_length=120, blank=True, default='')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['chunk', 'key'], name='unique_chunk_entity')]
        indexes = [models.Index(fields=['key', 'document'], name='kb_mention_key_doc_idx')]


class ModelUsage(models.Model):
    """Daily per-owner, per-route totals. Holds counts only, never content."""
    owner_sub = models.CharField(max_length=120)
    day = models.DateField()
    route = models.CharField(max_length=60)
    calls = models.PositiveIntegerField(default=0)
    failures = models.PositiveIntegerField(default=0)
    input_tokens = models.PositiveBigIntegerField(default=0)
    output_tokens = models.PositiveBigIntegerField(default=0)
    cost_micros = models.PositiveBigIntegerField(default=0)
    reserved_tokens = models.PositiveBigIntegerField(default=0)
    reserved_micros = models.PositiveBigIntegerField(default=0)
    # Calls whose outcome is unknown. Estimates, kept apart from measured usage but counted against limits.
    uncertain_tokens = models.PositiveBigIntegerField(default=0)
    uncertain_micros = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner_sub', 'day', 'route'], name='unique_daily_model_usage')]


class ModelReservation(models.Model):
    """One model call. The unique request ID makes a repeated delivery harmless.

    reserved -> settled (measured), released (certainly not run) or uncertain
    (may have run). An uncertain call keeps its reservation until an operator
    reconciles it. Never add prompt or answer text here.
    """
    owner_sub = models.CharField(max_length=120)
    request_id = models.UUIDField()
    attempt = models.PositiveSmallIntegerField()
    trace = models.CharField(max_length=32, default=trace_id, blank=True, editable=False)  # Correlation ID of the request that started it.
    usage = models.ForeignKey(ModelUsage, related_name='reservations', on_delete=models.CASCADE)
    status = models.CharField(max_length=10, default='reserved')
    tokens = models.PositiveBigIntegerField()
    micros = models.PositiveBigIntegerField()
    input_tokens = models.PositiveBigIntegerField(null=True)
    output_tokens = models.PositiveBigIntegerField(null=True)
    cost_micros = models.PositiveBigIntegerField(null=True)
    reason = models.CharField(max_length=20, blank=True)
    first_token_ms = models.FloatField(null=True)
    elapsed_ms = models.FloatField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner_sub', 'request_id', 'attempt'], name='unique_model_attempt')]
        indexes = [models.Index(fields=['status', 'expires_at'], name='kb_reservation_expiry_idx')]


class AiRun(models.Model):
    """One AI search execution. Never add question, answer or evidence text here."""
    owner_sub = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    mode = models.CharField(max_length=10)
    status = models.CharField(max_length=20)
    language = models.CharField(max_length=2)
    kind = models.CharField(max_length=10)
    elapsed_ms = models.FloatField()
    confidence = models.FloatField(default=0)
    evidence_count = models.PositiveSmallIntegerField(default=0)
    rounds = models.PositiveSmallIntegerField(default=1)
    stages = models.JSONField(default=dict)
    route = models.CharField(max_length=60, blank=True)
    reason = models.CharField(max_length=20, blank=True)     # Why there was no answer, or the last step before a failure.
    trace = models.CharField(max_length=32, default=trace_id, blank=True, editable=False)  # Correlation ID of the request that started it.

    class Meta:
        indexes = [models.Index(fields=['owner_sub', '-created_at'], name='kb_airun_owner_time_idx')]


class AiAuditEvent(models.Model):
    """Append-only, hash-chained per owner. Write only through governance.audit."""
    owner_sub = models.CharField(max_length=120)
    created_at = models.DateTimeField(db_index=True)
    action = models.CharField(max_length=20)
    detail = models.JSONField(default=dict)
    previous = models.CharField(max_length=64, blank=True)
    digest = models.CharField(max_length=64)

    class Meta:
        indexes = [models.Index(fields=['owner_sub', 'id'], name='kb_aiaudit_owner_idx')]


class ReliabilityRun(models.Model):
    """One measured report. Holds results on synthetic questions, never anyone's documents."""
    kind = models.CharField(max_length=10)  # synthetic, live or human
    report = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['kind', '-id'], name='kb_reliability_kind_idx')]
