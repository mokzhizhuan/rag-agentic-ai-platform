"""The same Research workload for any checkout: cold starts, then 1, 2 and 4 people at once.

    cd backend && python ../scripts/operations/research_load.py --backend . --save load.json

Uses an opened question set, made-up documents and a temporary owner that is removed afterwards. Needs the database
and local models of the checkout. Asks the model server to unload its models before each cold start.
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
options.add_argument("--backend", type=Path, default=Path("."))
options.add_argument("--set", default="development4")
options.add_argument("--users", type=int, nargs="+", default=[1, 2, 4])
options.add_argument("--questions", type=int, default=48)
options.add_argument("--cold", type=int, default=3)
options.add_argument("--save", type=Path)
args = options.parse_args()
sys.path.insert(0, str(args.backend.resolve()))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402
django.setup()
import requests  # noqa: E402
from django.db import connection  # noqa: E402
from contextlib import contextmanager  # noqa: E402
from core import ai_resources  # noqa: E402
from knowledge import ai_search, ml_search, reliability, research_chat  # noqa: E402
from knowledge.management.commands.measure_reliability import Command  # noqa: E402
from knowledge.reliability_sets import SEALED, load  # noqa: E402

if args.set == SEALED:
    sys.exit("A sealed set is not a workload.")
URL, http = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434").rstrip("/"), requests.Session()


turn, waits = ai_resources._short, []


@contextmanager
def timed_turn():
    """How long a short model call waited for its turn. The app's own total is lost between the steps of a run."""
    start = time.perf_counter()
    with turn():
        waits.append((time.perf_counter() - start) * 1000)
        yield


ai_resources._short = timed_turn


def loaded():
    try:
        return http.get(URL + "/api/ps", timeout=10).json().get("models", [])
    except (requests.RequestException, ValueError):
        return []


def forget():
    """Nothing kept from an earlier question."""
    ml_search.vectors.clear()
    if hasattr(ai_search, "judgements"):
        ai_search.judgements.clear()


def unload():
    for model in loaded():
        for path, body in (("generate", {}), ("embed", dict(input=[]))):
            http.post(f"{URL}/api/{path}", json=dict(body, model=model["name"], keep_alive=0), timeout=60)
    time.sleep(2)


def resident_mb():
    """This process and every model process on this machine, when they can be seen."""
    lines = subprocess.run(["ps", "-eo", "pid,rss,args"], capture_output=True, text=True).stdout.splitlines()[1:]
    rows = [line.split(None, 2) for line in lines]
    return round(sum(int(r[1]) for r in rows if int(r[0]) == os.getpid() or len(r) > 2 and ("llama-server" in r[2] or "ollama runner" in r[2])) / 1024)


def ask(question, owner):
    start, first, status = time.perf_counter(), None, "incomplete"
    try:
        for kind, value in research_chat.stream(question, owner):
            if kind == "result":
                status, first = value["status"], time.perf_counter() - start    # Checked words are shown at once, not one by one.
                if any(line in value["answer"] for line in getattr(research_chat, "UNCHECKED", ())):
                    status = "model_unavailable"
    except Exception as error:
        status = type(error).__name__
    finally:
        connection.close()
    return dict(ms=(time.perf_counter() - start) * 1000, first_ms=first and first * 1000, status=status)


def failed(row):
    return row["status"] not in ("answered", "conflict", "excerpt", "abstained", "no_evidence")


def main():
    questions, command, owner = load(args.set), Command(), f"reliability:{uuid4()}"
    command.questions = questions
    report = dict(set=args.set, settings={k: v for k, v in sorted(os.environ.items()) if k.startswith("RAG_") and "TOKEN" not in k}, processors=os.cpu_count(), levels={})
    try:
        for name, text in questions.mine.items():
            command.add(owner, name, text)
        asked = [c.question for c in questions.cases][:args.questions]
        report["cold_ms"] = []
        for question in asked[:args.cold]:
            unload(); forget()
            report["cold_ms"].append(round(ask(question, owner)["ms"]))
        for question in asked[-3:]:
            ask(question, owner)
        from knowledge.models import AiRun
        for users in args.users:
            forget(); waits.clear()
            before, peak, stop = AiRun.objects.filter(owner_sub=owner).count(), [resident_mb()], threading.Event()

            def watch():
                while not stop.wait(1):
                    peak.append(resident_mb())
            watcher = threading.Thread(target=watch); watcher.start()
            start = time.perf_counter()
            with ThreadPoolExecutor(users) as pool:
                rows = list(pool.map(lambda q: ask(q, owner), asked))
            elapsed = time.perf_counter() - start
            stop.set(); watcher.join()
            stages = list(AiRun.objects.filter(owner_sub=owner).order_by("pk").values_list("stages", flat=True))[before:]
            done = [r for r in rows if not failed(r)]
            report["levels"][str(users)] = dict(
                asked=len(rows), completed=len(done), failed={s: sum(r["status"] == s for r in rows) for s in sorted({r["status"] for r in rows if failed(r)})},
                latency=reliability.latency([r["ms"] for r in done]), first_useful=reliability.latency([r["first_ms"] for r in done]),
                queue_per_call=reliability.latency(waits), queue_per_question_ms=round(sum(waits) / len(rows)), judging=reliability.latency([s["judging"] for s in stages if s.get("judging")]),
                per_second=round(len(rows) / elapsed, 2), peak_memory_mb=max(peak))
        report["models"] = {m["name"]: round(m.get("size", 0) / 2**20) for m in loaded()}
    finally:
        command.clean([owner])
    text = json.dumps(report, indent=1)
    if args.save:
        args.save.write_text(text + "\n", "utf-8")
    print(text)


main()
