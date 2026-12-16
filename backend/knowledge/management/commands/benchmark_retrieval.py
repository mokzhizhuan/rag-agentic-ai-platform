import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from knowledge.retrieval_benchmark import run_benchmark


class Command(BaseCommand):
    help = 'Run local retrieval-only benchmark with an explicit authorized document corpus.'

    def add_arguments(self, parser):
        parser.add_argument('--owner', required=True)
        parser.add_argument('--dataset', required=True)
        parser.add_argument('--repeats', type=int, default=3)

    def handle(self, *args, **options):
        try:
            path=Path(options['dataset'])
            with path.open('rb') as f:
                raw=f.read(1000001)
            if len(raw)>1000000:
                raise ValueError('Dataset too large.')
            result=run_benchmark(json.loads(raw.decode('utf-8-sig')), options['owner'], options['repeats'])
        except Exception as exc:
            raise CommandError('Benchmark failed: '+type(exc).__name__) from exc
        self.stdout.write(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))
