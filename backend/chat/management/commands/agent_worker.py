from time import sleep
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from ai_frameworks.langgraph_agent.advanced.admission import AdvancedBusy
from chat.durable_execution import process_one

class Command(BaseCommand):
    help='Process durable read-only agent runs. Run as one supervised worker.'
    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')
    def handle(self, *args, **options):
        while True:
            close_old_connections()
            try: worked=process_one()
            except AdvancedBusy: worked=False
            finally: close_old_connections()
            if options['once']: return
            if not worked: sleep(2)
