"""Trusted operator command. Only the built-in synthetic corpus is embedded."""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ... import neural_rerank, rerank_benchmark as benchmark
from ...embeddings import config, embed
from ...multilingual_cases import CASES


class Command(BaseCommand):
    help = "Evaluate the reranker on held-out topics and optionally save weights for this embedding model"

    def add_arguments(self, parser):
        parser.add_argument("--live", action="store_true", help="Use the configured Ollama embedding model")
        parser.add_argument("--save", type=Path, help="Write weights trained on every topic")

    def handle(self, live, save, **options):
        provider, model = config()
        if live and provider != "ollama":
            raise CommandError("Live training requires local Ollama embeddings.")
        source = f"{provider}:{model}" if live else "offline-proxy"
        similarity = benchmark.live_similarity(embed) if live else benchmark.offline_similarity
        self.stdout.write(json.dumps(benchmark.report(benchmark.evaluate(similarity, source)), indent=2))
        if save:
            weights = benchmark.fit(CASES, similarity, source).to_dict()
            neural_rerank.Network.from_dict(weights)
            save.write_text(json.dumps(weights), encoding="utf8")
            self.stdout.write(f"Saved {source} weights to {save}")
