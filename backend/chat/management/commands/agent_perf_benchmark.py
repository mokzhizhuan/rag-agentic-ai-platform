"""Administrator-only local benchmark; does not create AgentRun or approvals."""
import json
import os
from statistics import median
from time import monotonic
from unittest.mock import patch

from django.core.management.base import BaseCommand, CommandError
from knowledge.models import KnowledgeDocument
from ai_frameworks.langgraph_agent.advanced.registry import dispatch, configured_transport
from ai_frameworks.langgraph_agent.performance import capture


class Command(BaseCommand):
    help = 'Compare uncached and repeated embedding queries locally (read-only, no agent runs).'

    def add_arguments(self, parser):
        parser.add_argument('--owner-document-id', type=int, required=True)
        parser.add_argument('--question', required=True)
        parser.add_argument('--repeats', type=int, default=3)
        parser.add_argument('--transport', choices=['configured','native','mcp'], default='configured')

    def handle(self, *args, **options):
        count = options['repeats']
        if not 2 <= count <= 5:
            raise CommandError('Repeats must be between 2 and 5.')
        doc = KnowledgeDocument.objects.filter(pk=options['owner_document_id'],status='ready',embedding_provider='ollama').first()
        if doc is None:
            raise CommandError('Ready local-embedding document not found.')
        transport = configured_transport() if options['transport']=='configured' else options['transport']
        samples = []
        reference = None
        consistent = True
        try:
            for label, enabled, n in [('uncached', '0', count), ('cache_enabled', '1', count+1)]:
                with patch.dict(os.environ, {'RAG_AGENT_TOOL_TRANSPORT':transport, 'RAG_AGENT_EMBED_CACHE':enabled}):
                    for i in range(n):
                        with capture() as profile:
                            start = monotonic()
                            result = dispatch('knowledge_search', {'question':options['question']}, doc.owner_sub)
                            elapsed = round((monotonic()-start)*1000,2)
                        if reference is None:
                            reference = result
                        else:
                            consistent = consistent and result == reference
                        samples.append({'group':label,'sample':i+1,'total_ms':elapsed,'passage_count':len(result),**profile})
        except Exception:
            raise CommandError('Benchmark failed; check local model and database availability.') from None
        groups = {label:[s['total_ms'] for s in samples if s['group']==label] for label in ('uncached','cache_enabled')}
        hits = [s['total_ms'] for s in samples if s.get('embedding_cache')=='hit']
        report = {'transport':transport,'samples':samples,'same_retrieved_passages':consistent,
                  'uncached_median_ms':round(median(groups['uncached']),2),
                  'cache_enabled_median_ms':round(median(groups['cache_enabled']),2),
                  'observed_cache_hits':len(hits),'hit_median_ms':round(median(hits),2) if hits else None,
                  'note':'Cache-cold is not model-cold. Stages overlap. No model unload or answer generation.'}
        self.stdout.write(json.dumps(report,indent=2))
