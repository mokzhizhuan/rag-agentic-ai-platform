"""The same workload for any checkout: cold starts, then 1, 2 and 4 people at once, in Research, in Standard or half in each.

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
options.add_argument("--mode", choices=("research", "standard", "mixed"), default="research")
options.add_argument("--container", help="Also read memory, stops and swap of this model server container")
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


def container():
    """What the kernel counted for the model server: MiB in use that cannot be dropped, the peak with files, and processes it stopped."""
    if not args.container:
        return {}
    read = lambda *names: next((r.stdout for n in names if (r := subprocess.run(["docker", "exec", args.container, "cat", "/sys/fs/cgroup/" + n], capture_output=True, text=True)).returncode == 0), "")
    pairs = lambda text: {k: int(v) for k, v in (line.split()[:2] for line in text.splitlines() if len(line.split()) >= 2) if v.isdigit()}
    stat, events = pairs(read("memory/memory.stat", "memory.stat")), pairs(read("memory/memory.oom_control", "memory.events"))
    host = pairs(Path("/proc/meminfo").read_text().replace(":", " "))
    return dict(kept_mb=stat.get("rss", stat.get("anon", 0)) >> 20, peak_mb=int(read("memory/memory.max_usage_in_bytes", "memory.peak") or 0) >> 20,
                killed=events.get("oom_kill", 0), host_available_mb=host["MemAvailable"] >> 10, host_swap_used_mb=host["SwapTotal"] - host["SwapFree"] >> 10)


def ask_standard(question, owner):
    """The whole path a browser uses for Standard: the API, search, and a written answer."""
    from core.authentication import TokenUser
    from rest_framework.test import APIClient
    client = APIClient()
    client.force_authenticate(user=TokenUser(dict(sub=owner, iat=int(time.time()), realm_access=dict(roles=["rag-user"]))))
    start, first, body = time.perf_counter(), None, b""
    try:
        reply = client.post("/api/chat/ask-stream/", dict(question=question, mode="rag", engine="custom", provider="ollama", retrieval_profile="standard"))
        for part in reply.streaming_content if reply.status_code == 200 else [reply.content]:
            body += part if isinstance(part, bytes) else part.encode()
            first = first or (time.perf_counter() - start if b"event: token" in body else None)
        status = "answered" if b"event: done" in body else f"error_{reply.status_code}"
    except Exception as error:
        status = type(error).__name__
    finally:
        connection.close()
    return dict(ms=(time.perf_counter() - start) * 1000, first_ms=first and first * 1000, status=status, standard=True)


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
    report = dict(set=args.set, mode=args.mode, settings={k: v for k, v in sorted(os.environ.items()) if k.startswith("RAG_") and "TOKEN" not in k}, processors=os.cpu_count(), levels={})
    try:
        for name, text in questions.mine.items():
            command.add(owner, name, text)
        asked = [c.question for c in questions.cases][:args.questions]
        report["cold_ms"] = []
        for question in asked[:args.cold]:
            unload(); forget()
            report["cold_ms"].append(round((ask_standard if args.mode == "standard" else ask)(question, owner)["ms"]))
        for question in asked[-3:]:
            ask(question, owner)
        from knowledge.models import AiRun
        for users in args.users:
            forget(); waits.clear()
            before, peak, stop = AiRun.objects.filter(owner_sub=owner).count(), [resident_mb()], threading.Event()
            kept = [0]

            def watch():
                while not stop.wait(1):
                    peak.append(resident_mb())
                    kept.append(container().get("kept_mb", 0))
            watcher = threading.Thread(target=watch); watcher.start()
            start = time.perf_counter()
            with ThreadPoolExecutor(users) as pool:
                standard = [args.mode == "standard" or args.mode == "mixed" and n % 2 == 1 for n in range(len(asked))]
                rows = list(pool.map(lambda q, plain: (ask_standard if plain else ask)(q, owner), asked, standard))
            elapsed = time.perf_counter() - start
            stop.set(); watcher.join()
            stages = list(AiRun.objects.filter(owner_sub=owner).order_by("pk").values_list("stages", flat=True))[before:]
            done = [r for r in rows if not failed(r)]
            part = lambda chosen: dict(asked=len(chosen), completed=sum(not failed(r) for r in chosen), latency=reliability.latency([r["ms"] for r in chosen if not failed(r)]),
                                       first_useful=reliability.latency([r["first_ms"] for r in chosen if not failed(r) and r["first_ms"]]))
            report["levels"][str(users)] = dict(
                by_mode=dict(standard=part([r for r in rows if r.get("standard")]), research=part([r for r in rows if not r.get("standard")])),
                container=dict(container(), most_kept_mb=max(kept)),
                asked=len(rows), completed=len(done), failed={s: sum(r["status"] == s for r in rows) for s in sorted({r["status"] for r in rows if failed(r)})},
                latency=reliability.latency([r["ms"] for r in done]), first_useful=reliability.latency([r["first_ms"] for r in done if r["first_ms"]]),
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
