from time import sleep
import os
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections
from ai_frameworks.langgraph_agent.advanced.admission import AdvancedBusy
from ai_frameworks.langgraph_agent.performance import poll_interval
from chat.durable_execution import process_one
from connectors.sync import process_one as sync_sources

class Command(BaseCommand):
    help='Process durable read-only agent runs. Run as one supervised worker.'
    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')
    def handle(self, *args, **options):
        if os.getenv('RAG_TASK_EXECUTION_MODE', 'polling') != 'polling':
            raise CommandError('Polling worker disabled in this execution mode.')
        # Only the durable worker opts in by default; other routes retain their
        # original behaviour unless explicitly enabled by the operator.
        os.environ.setdefault('RAG_AGENT_EMBED_CACHE', '1')
        interval = poll_interval(os.getenv('RAG_AGENT_IDLE_POLL_SECONDS', '2'))
        while True:
            close_old_connections()
            try: worked=process_one()
            except AdvancedBusy: worked=False
            else: worked=sync_sources() or worked
            finally: close_old_connections()
            if options['once']: return
            if not worked: sleep(interval)
