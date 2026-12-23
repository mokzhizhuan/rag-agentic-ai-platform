"""Trusted operator demo. Run only with authorized documents and a local Ollama host."""
import asyncio
import json
import os
from django.core.management.base import BaseCommand
from ...evaluation_dashboard import observe
from ...workflow_gateway import Gateway, ollama, workflow


class Command(BaseCommand):
    help = "Generate a research answer with local Ollama and optional fallback model"

    def add_arguments(self, parser):
        parser.add_argument("--owner", required=True)
        parser.add_argument("--documents", nargs="+", type=int, required=True)
        parser.add_argument("--question", required=True)
        parser.add_argument("--model", required=True)
        parser.add_argument("--fallback")
        parser.add_argument("--events", help="Append provider measurements to a local JSONL file")

    def handle(self, **options):
        url = os.environ.get("OLLAMA_BASE_URL", "http://ollama:11434")
        models = [options["model"], options["fallback"]]
        routes = {m: ollama(url, m) for m in models if m}
        if options["events"]:
            def emit(event):
                with open(options["events"], "a", encoding="utf8") as stream:
                    stream.write(json.dumps(event) + "\n")
            routes = {m: observe(m, call, emit) for m, call in routes.items()}
        gateway = Gateway(routes)
        result = asyncio.run(workflow(gateway, options["question"], options["owner"],
                                      options["documents"]))
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
