"""Administrator-only safe readiness diagnostic; no model inference."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand
from core.integration import worker_process_observed
from core.integration_views import snapshot


class Command(BaseCommand):
    help = 'Report local connectivity/configuration, or observe the worker PID 1 command.'

    def add_arguments(self, parser):
        parser.add_argument('--worker', choices=['agent_worker','generation_worker'])

    def handle(self, *args, **options):
        worker = options['worker']
        if worker:
            try:
                with Path('/proc/1/cmdline').open('rb') as handle:
                    observed = worker_process_observed(worker, handle.read(4096))
            except OSError:
                observed = False
            result = {'worker':worker,'process_observed':observed,'note':'PID 1 command only; actual job progress not verified.'}
        else:
            result = snapshot()
        self.stdout.write(json.dumps(result,indent=2))
