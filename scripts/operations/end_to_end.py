"""One pass through a running self-hosted stack, the way people use it: real sign-in, HTTPS, workers, database and local models.

    python3 scripts/operations/end_to_end.py --url https://rag-staging.example.com --disposable --save report.json -- \\
        docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml

ONLY FOR A DISPOSABLE STACK: it creates people, stops services and kills the worker. Everything after "--" is the
Compose command of that stack. Needs the package "requests". The people it creates are removed at the end.
"""
import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import requests

ROOT = Path(__file__).resolve().parents[2]
options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
options.add_argument("--url", required=True)
options.add_argument("--disposable", action="store_true", help="Confirm that nothing in this stack has to be kept")
options.add_argument("--insecure", action="store_true", help="Accept a certificate that this computer does not know")
options.add_argument("--only", nargs="*", default=[], help="Run only the checks whose name contains one of these words")
options.add_argument("--load", type=int, nargs="+", metavar="PEOPLE", help="Measure speed for this many people at once instead of running the checks")
options.add_argument("--mode", choices=("standard", "mixed"), default="mixed", help="With --load: Standard only, or every second question in Research")
options.add_argument("--questions", type=int, default=24, help="With --load: questions per level")
options.add_argument("--starts", type=int, default=0, help="With --load: first restart the model server this many times, each time index a document and ask in Standard")
options.add_argument("--fill", type=Path, metavar="FILE", help="Leave two people with documents, conversations and waiting work in the stack, and write what a restored copy must hold. The file has their passwords")
options.add_argument("--restored", type=Path, metavar="FILE", help="Check a restored copy against that file")
options.add_argument("--save", type=Path)
options.add_argument("compose", nargs="+")
args = options.parse_args()
if not args.disposable:
    sys.exit("This stops services and kills the worker. Add --disposable if nothing in the stack has to be kept.")
URL, RUN, results, checks = args.url.rstrip("/"), secrets.token_hex(3), [], []
if args.insecure:
    requests.packages.urllib3.disable_warnings()


def compose(*words, given=None, check=True, **settings):
    done = subprocess.run([*args.compose, *words], env=dict(os.environ, **settings), input=given, capture_output=True, text=True)
    if check and done.returncode:
        raise RuntimeError(f"{words[:3]}: {done.stderr[-300:]}")
    return done.stdout.strip()


def manage(code):
    """Read-only facts from the database, printed as JSON."""
    return json.loads(compose("exec", "-T", "backend", "python", "manage.py", "shell", "--no-imports", given="import json\n" + code + "\n").splitlines()[-1])


ADMIN = """
import json, sys, urllib.parse, urllib.request
given = json.load(sys.stdin)
def call(method, path, body=None, token=None, form=False):
    data = None if body is None else urllib.parse.urlencode(body).encode() if form else json.dumps(body).encode()
    headers = {"Content-Type": "application/x-www-form-urlencoded" if form else "application/json", **({"Authorization": "Bearer " + token} if token else {})}
    with urllib.request.urlopen(urllib.request.Request("http://keycloak:8080/auth" + path, data, headers, method=method), timeout=60) as reply:
        text = reply.read(); return json.loads(text) if text else None
token = call("POST", "/realms/master/protocol/openid-connect/token", dict(grant_type="password", client_id="admin-cli", username=given["name"], password=given["password"]), form=True)["access_token"]
print(json.dumps([call(m, "/admin/realms/rag-app" + p, b, token) for m, p, b in given["calls"]]))
"""


def keycloak(*calls):
    """Administration from inside the stack; it is not reachable from outside."""
    name, password = compose("exec", "-T", "keycloak", "sh", "-c", 'echo "${KC_BOOTSTRAP_ADMIN_USERNAME:-admin}"; cat /run/secrets/keycloak_admin_password 2>/dev/null || echo "$KC_BOOTSTRAP_ADMIN_PASSWORD"').splitlines()
    return json.loads(compose("exec", "-T", "backend", "python", "-c", ADMIN, given=json.dumps(dict(name=name, password=password, calls=calls))))


class Person:
    def __init__(self, name, role, known=None):
        self.name, self.password, self.web = f"{name}-{RUN}", secrets.token_urlsafe(18), requests.Session()
        self.web.verify = not args.insecure
        self.web.trust_env = False
        if known:
            self.name, self.password, self.id = known["name"], known["password"], known["id"]
            return
        keycloak(("POST", "/users", dict(username=self.name, enabled=True, email=f"{self.name}@example.com", firstName="Test", lastName="Person", emailVerified=True,
                                         credentials=[dict(type="password", value=self.password, temporary=False)])))
        found, *known = keycloak(("GET", f"/users?exact=true&username={self.name}", None), *([("GET", f"/roles/{role}", None)] if role else []))
        self.id, self.role = found[0]["id"], known
        if role:
            keycloak(("POST", f"/users/{self.id}/role-mappings/realm", self.role))
        self.sign_in()

    def sign_in(self):
        """Authorization code with PKCE through the real sign-in page."""
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.web.cookies.clear()
        page = self.web.get(f"{URL}/auth/realms/rag-app/protocol/openid-connect/auth", timeout=60, params=dict(
            client_id="rag-frontend", response_type="code", scope="openid", redirect_uri=URL + "/", code_challenge=challenge, code_challenge_method="S256"))
        form = unescape(re.search(r'action="([^"]+)"', page.text)[1])
        reply = self.web.post(form, data=dict(username=self.name, password=self.password), allow_redirects=False, timeout=60)
        code = parse_qs(urlparse(reply.headers["Location"]).query)["code"][0]
        answer = self.web.post(f"{URL}/auth/realms/rag-app/protocol/openid-connect/token", timeout=60, data=dict(
            grant_type="authorization_code", client_id="rag-frontend", code=code, redirect_uri=URL + "/", code_verifier=verifier))
        answer.raise_for_status()
        self.token, self.until = answer.json()["access_token"], time.time() + answer.json()["expires_in"] - 30

    def __call__(self, method, path, fresh=True, **more):
        if fresh and time.time() > self.until:
            self.sign_in()
        return self.web.request(method, f"{URL}/api/{path}", headers={"Authorization": f"Bearer {self.token}"}, timeout=more.pop("timeout", 240), **more)

    def upload(self, name, data):
        for _ in range(10):
            reply = self("POST", "knowledge/documents/", files=dict(file=(name, data)))
            if reply.status_code != 429:
                break
            time.sleep(min(int(reply.headers.get("Retry-After") or 10), 60))   # The limit of uploads per person and minute.
        return reply

    def ask(self, question, profile="standard", stop_after=None, begun=None, **more):
        """(events, seconds). events: [(name, data)] in the order they were streamed."""
        began, events, name = time.time(), [], None
        with self("POST", "chat/ask-stream/", json=dict(question=question, mode="rag", engine="custom", provider="ollama", retrieval_profile=profile, **more), stream=True) as reply:
            if reply.status_code != 200:
                return [("http", reply.status_code)], time.time() - began
            for line in reply.iter_lines(decode_unicode=True):
                if line.startswith("event: "):
                    name = line[7:]
                elif line.startswith("data: "):
                    events.append((name, json.loads(line[6:])))
                    if begun:
                        begun.set()
                    if stop_after and name == stop_after:
                        break
        return events, time.time() - began


def patient(person, question, profile="standard"):
    """Ten questions a minute are allowed, and these checks can be faster. Only that refusal is waited out, and it is printed."""
    for _ in range(4):
        events, seconds = person.ask(question, profile)
        if events[0] != ("http", 429):
            break
        print("     waiting for the question limit of", person.name, flush=True); time.sleep(20)
    return events, seconds


def last(events, name):
    return next((d for n, d in reversed(events) if n == name), None)


def answer(events):
    return "".join(d["text"] for n, d in events if n == "token")


def check(function):
    checks.append(function)
    return function


def expect(value, wanted=True, note=""):
    if value != wanted:
        raise AssertionError(f"{note or 'expected'} {wanted!r}, got {str(value)[:300]!r}")


def until(ready, seconds, note):
    end = time.time() + seconds
    while time.time() < end:
        if found := ready():
            return found
        time.sleep(1)
    raise AssertionError(f"{note}: not within {seconds} seconds")


@check
def signed_out_forbidden_and_unknown_are_different(w):
    plain = requests.Session(); plain.verify, plain.trust_env = not args.insecure, False
    expect(plain.get(f"{URL}/api/knowledge/documents/", timeout=30).status_code, 401, "signed out")
    expect(plain.get(f"{URL}/api/knowledge/documents/", headers={"Authorization": "Bearer " + w.alice.token[:-6] + "AAAAAA"}, timeout=30).status_code, 401, "changed signature")
    expect(w.nobody("GET", "knowledge/documents/").status_code, 403, "no role")
    expect(w.nobody.ask("When does the service counter close?")[0], [("http", 403)], "no role, chat")
    expect(w.alice("GET", "knowledge/ai-metrics/").status_code, 403, "a user on an engineering route")
    expect(plain.get(f"{URL}/auth/admin/", timeout=30).status_code, 404, "Keycloak administration from outside")


@check
def upload_until_ready(w):
    for path in sorted((ROOT / "docs/demo").glob("*.txt")):
        reply = w.alice.upload(path.name, path.read_bytes())
        expect(reply.status_code in (200, 201), True, reply.text)
        w.documents[path.name] = reply.json()["id"]
    ready = until(lambda: (d := w.alice("GET", "knowledge/documents/").json()) and all(x["status"] == "ready" for x in (d["results"] if isinstance(d, dict) and "results" in d else d.get("documents", d) if isinstance(d, dict) else d)) and d, 120, "documents ready")
    w.count = len(w.documents); return f"{w.count} documents ready"


@check
def a_standard_answer_is_streamed_saved_once_and_reopened(w):
    events, seconds = w.alice.ask("What is the price of the Harbour pump HP-200?")
    names = [n for n, _ in events]
    expect("done" in names and names.index("sources") < names.index("token"), True, str(names[:8]))
    expect(names.count("token") > 1, True, "streamed in pieces")
    done = last(events, "done"); w.standard = done["conversation"]["id"]
    saved = w.alice("GET", f"chat/conversations/{w.standard}/").json()["messages"]
    expect([m["role"] for m in saved], ["user", "assistant"], "messages")
    expect(saved[1]["content"], answer(events).strip(), "the saved answer is the streamed one")
    return f"{seconds:.1f} s"


@check
def research_links_two_documents_and_its_source_opens(w):
    events, seconds = w.alice.ask("HP-200のメーカーは何時間以内に修理依頼に対応しますか？", "research")
    text, used = answer(events), last(events, "sources")["sources"]
    expect("Tanaka Industrial" in text and "6 hours" in text, True, text)
    expect(sorted(s["filename"] for s in used), ["price-list-2025.txt", "service.txt"], "sources")
    for s in used:
        opened = w.alice("GET", f"knowledge/documents/{s['document_id']}/passages/{s['chunk_id']}/")
        expect(opened.status_code, 200, "open the source")
        expect(w.bob("GET", f"knowledge/documents/{s['document_id']}/passages/{s['chunk_id']}/").status_code, 404, "another person opens it")
    w.linked = last(events, "done")["conversation"]["id"]
    return f"{seconds:.1f} s"


@check
def a_question_in_other_words_and_a_refusal(w):
    text = answer(w.alice.ask("Where do I get rid of an old pump?", "research")[0])
    w.compact = "yard gate" in text
    refused = w.alice.ask("How heavy is the harbour pump HP-200?", "research")[0]
    expect(last(refused, "sources")["sources"], [], "a refusal shows no source"); expect("could not find enough evidence" in answer(refused), True, answer(refused))
    return "reworded question " + ("answered" if w.compact else "refused, as expected without RAG_RESEARCH_COMPACT=1")


@check
def other_people_and_administrators_see_nothing(w):
    for person in (w.bob, w.admin):
        listed = person("GET", "knowledge/documents/").text
        expect(any(n in listed for n in w.documents), False, person.name)
        for path in (f"knowledge/documents/{next(iter(w.documents.values()))}/", f"chat/conversations/{w.linked}/"):
            expect(person("GET", path).status_code, 404, f"{person.name} {path}")
        events = person.ask("When does the service counter close?", "research")[0]
        expect(re.search("17:30|18:00", json.dumps(events)), None, person.name)
    found = w.bob("POST", "knowledge/search/", json=dict(query="service counter")).text
    expect("17:30" in found, False, "search")
    expect(w.bob("DELETE", f"knowledge/documents/{next(iter(w.documents.values()))}/").status_code, 404, "delete")


@check
def a_background_run_and_an_export_stay_with_their_owner(w):
    body = dict(objective="Within how many hours does the maker of the HP-200 answer service requests?", request_id=str(uuid4()), mode="research")
    first = w.alice("POST", "chat/agent-runs/", json=body); expect(first.status_code, 202, first.text)
    expect(w.alice("POST", "chat/agent-runs/", json=body).json()["id"], first.json()["id"], "the same request twice")
    run = first.json()["id"]
    expect(w.bob("GET", f"chat/agent-runs/{run}/").status_code, 404); expect(w.admin("GET", f"chat/agent-runs/{run}/").status_code, 404)
    done = until(lambda: (r := w.alice("GET", f"chat/agent-runs/{run}/").json())["status"] not in ("queued", "running") and r, 180, "background run")
    expect(done["status"], "completed"); expect("6 hours" in done["answer"], True, done["answer"])
    made = w.alice("POST", "artifacts/jobs/", json=dict(prompt="Write one short sentence about pumps.", provider="ollama", format="text"))
    if made.status_code not in (200, 201, 202):
        return "run completed; file job not accepted: " + made.text[:120]
    job = made.json(); ident = job.get("id") or job["job"]["id"]
    end = until(lambda: (r := w.alice("GET", f"artifacts/jobs/{ident}/").json()) and (r.get("job", r))["status"] in ("completed", "failed", "cancelled") and r.get("job", r), 240, "file job")
    expect(end["status"], "completed", str(end)[:200])
    files = w.alice("GET", "artifacts/").json(); files = files.get("results", files.get("artifacts", files)) if isinstance(files, dict) else files
    pk = files[0]["id"]
    expect(w.alice("GET", f"artifacts/{pk}/download/").status_code, 200, "own export"); expect(w.bob("GET", f"artifacts/{pk}/download/").status_code, 404, "another person's export")


@check
def a_third_answer_at_once_is_refused(w):
    with ThreadPoolExecutor(3) as pool:
        codes = [e[0][1] if e[0][0] == "http" else 200 for e, _ in pool.map(lambda n: w.alice.ask(n, "research"), ("Who trains people on the HP-200?", "Which protection do operators wear?", "What is the maximum pressure of the pump by Tanaka Industrial?"))]
    expect(sorted(codes)[-1], 429, str(codes))


@check
def two_questions_of_one_person_at_once(w):
    began = time.time()
    with ThreadPoolExecutor(2) as pool:
        both = list(pool.map(lambda q: w.alice.ask(q, "research")[0], ["When does the service counter close?"] * 2))
    expect([bool(last(e, "done")) for e in both], [True, True]); expect(answer(both[0]), answer(both[1]))
    again = w.alice.ask("When does the service counter close?", "research")[1]
    expect(time.time() - began < 60, True, "no 30-second stall")
    return f"{time.time() - began:.1f} s for all three, the last {again:.1f} s"


@check
def standard_stays_usable_beside_research(w):
    questions = ["How long is the warranty on products from the maker of the HP-200?", "How many people work for the maker of the HP-200?", "What did the HP-200 cost in 2025?"]
    with ThreadPoolExecutor(4) as pool:
        busy = [pool.submit(patient, p, q, "research") for p, q in zip((w.alice, w.bob, w.bob), questions)]   # One person may have two answers in progress.
        events, seconds = patient(w.alice, "What is the price of the Harbour pump HP-200?")
        expect(bool(last(events, "done")), True, str(events[-1])); expect(all(last(b.result()[0], "done") for b in busy), True)
    return f"Standard {seconds:.1f} s"


@check
def closing_the_browser_saves_nothing_half(w):
    count = "from chat.models import ChatMessage; print(json.dumps(ChatMessage.objects.count()))"
    before = manage(count)
    w.alice.ask("Describe the Harbour pump HP-200 in detail.", stop_after="token")
    events, seconds = w.alice.ask("How often is the HP-200 checked?", "research")   # Needs the turn the aborted answer had.
    expect(bool(last(events, "done")), True); expect(seconds < 45, True, "the turn was given back")
    expect(manage(count), before + 2, "messages: the second question and its answer, nothing of the first")
    return f"next answer {seconds:.1f} s"


@check
def a_killed_worker_loses_and_repeats_nothing(w):
    ids = []
    for question in ("Which company makes the pump that must be checked every 6 months?", "How long is the warranty of the company that answers service requests within 6 hours?"):
        ids.append(w.alice("POST", "chat/agent-runs/", json=dict(objective=question, request_id=str(uuid4()), mode="research")).json()["id"])
    end = time.time() + 60
    while w.alice("GET", f"chat/agent-runs/{ids[0]}/").json()["status"] == "queued" and time.time() < end:
        time.sleep(.05)
    compose("kill", "-s", "SIGKILL", "celery-worker"); compose("up", "-d", "--no-deps", "celery-worker")
    ended = [until(lambda i=i: (r := w.alice("GET", f"chat/agent-runs/{i}/").json())["status"] not in ("queued", "running") and r, 240, "after the restart") for i in ids]
    expect([r["status"] for r in ended], ["completed", "completed"])
    recovered = sum(e.get("status") == "recovered" for r in ended for e in r["events"])
    expect(recovered > 0, True, "the worker died in the middle of a run")
    return f"recovered: {recovered}"


@check
def a_cancelled_run_ends_and_keeps_nothing(w):
    run = w.alice("POST", "chat/agent-runs/", json=dict(objective="How many people work for the maker of the HP-200?", request_id=str(uuid4()), mode="research")).json()["id"]
    w.alice("POST", f"chat/agent-runs/{run}/cancel/", json={})
    ended = until(lambda: (r := w.alice("GET", f"chat/agent-runs/{run}/").json())["status"] not in ("queued", "running") and r, 90, "cancelled")
    expect((ended["status"], ended["answer"]), ("cancelled", ""))


@check
def a_model_that_is_away_is_an_error_and_comes_back(w):
    compose("stop", "ollama")
    try:
        for profile in ("standard", "research"):
            events = w.alice.ask("What is the maximum pressure of the harbour pump HP-200?", profile)[0]
            said = answer(events)
            expect(bool(last(events, "error")) or "could not be checked" in said, True, f"{profile}: {str(events[-1])[:200]}")
            expect("could not find enough evidence" in said and "could not be checked" not in said, False, "an outage is not a refusal")
        expect(w.alice("GET", f"chat/conversations/{w.linked}/").status_code, 200, "history without a model")
    finally:
        compose("up", "-d", "--no-deps", "--wait", "ollama")
    ok = until(lambda: last(w.alice.ask("When does the service counter close?", "research")[0], "done"), 150, "recovery")
    return "recovered"


@check
def a_full_queue_is_said_and_costs_nothing(w):
    wait = int(compose("exec", "-T", "backend", "sh", "-c", "echo ${RAG_AI_QUEUE_SECONDS:-0}") or 0) or 30
    holder = threading.Thread(target=compose, args=("exec", "-T", "db", "psql", "-U", "raguser", "-d", "ragdb", "-c", f"select pg_advisory_lock(1101003,90), pg_sleep({wait + 12})"), kwargs=dict(check=False)); holder.start()
    until(lambda: manage("from django.db import connection\nwith connection.cursor() as c:\n    c.execute(\"select count(*) from pg_locks where locktype='advisory' and classid=1101003 and objid=90 and granted\")\n    n = c.fetchone()[0]\n\nprint(json.dumps(n))"), 30, "the queue is held")
    count = "from chat.models import ChatMessage; print(json.dumps(ChatMessage.objects.count()))"; before = manage(count)
    events, seconds = w.alice.ask("What is the price of the Harbour pump HP-200?")   # Standard always needs the model; Research may answer by rules alone.
    expect(bool(last(events, "error")), True, str(events[-1])[:200]); expect(manage(count), before, "messages"); holder.join()
    expect(bool(last(w.alice.ask("What is the price of the Harbour pump HP-200?")[0], "done")), True, "afterwards")
    return f"said after {seconds:.0f} s"


@check
def a_role_taken_away_ends_an_answer_in_flight(w):
    result = {}
    begun = threading.Event()
    asking = threading.Thread(target=lambda: result.update(events=w.carol.ask("Tell me everything about the pumps.", begun=begun)[0]))
    w.carol.upload("pumps.txt", b"The pumps were painted blue in 1998. The pumps are cleaned every spring by the harbour crew. The pumps have twelve bolts each.")
    until(lambda: '"ready"' in w.carol("GET", "knowledge/documents/").text.replace("'", '"'), 60, "ready")
    asking.start(); expect(begun.wait(60), True, "the answer has begun")
    old = w.carol.token
    compose("exec", "-T", "backend", "python", "manage.py", "access", "--revoke", w.carol.id)
    asking.join()
    expect((last(result["events"], "error") or {}).get("code"), "access_revoked", str(result["events"][-1])[:200]); expect(last(result["events"], "done"), None)
    expect(w.carol("GET", "chat/conversations/", fresh=False).status_code in (401, 403), True, "the same sign-in")
    expect(manage(f"from chat.models import Conversation; print(json.dumps(Conversation.objects.filter(owner_sub='{w.carol.id}').count()))"), 0, "conversations")
    keycloak(("DELETE", f"/users/{w.carol.id}/role-mappings/realm", w.carol.role))
    until(lambda: int(time.time()) > int(json.loads(base64.urlsafe_b64decode(old.split(".")[1] + "=="))["iat"]) + 1, 5, "a later sign-in time"); w.carol.sign_in()
    expect(w.carol("GET", "chat/conversations/").status_code, 403, "a new sign-in without the role")


@check
def switching_the_experiments_off_keeps_everything(w):
    off = dict(RAG_RESEARCH_COMPACT="0", RAG_RESEARCH_ROUTING="0")   # Not OLLAMA_EMBED_MAPPED: a server with 3.5 GB for models needs it either way.
    try:
        compose("up", "-d", "--no-deps", "--wait", "backend", "celery-worker", **off)
        expect(compose("exec", "-T", "backend", "sh", "-c", "echo $RAG_RESEARCH_COMPACT$RAG_RESEARCH_ROUTING"), "00", "settings")
        expect(w.alice("GET", "knowledge/documents/").text.count('"ready"'), w.count, "documents still ready")
        expect("6 hours" in w.alice("GET", f"chat/conversations/{w.linked}/").text, True, "an answer given with the experiment on")
        events = w.alice.ask("HP-200のメーカーは何時間以内に修理依頼に対応しますか？", "research")[0]
        expect("6 hours" in answer(events), True, answer(events)); expect(bool(last(w.alice.ask("What is the price of the Harbour pump HP-200?")[0], "done")), True, "Standard")
    finally:
        compose("up", "-d", "--no-deps", "--wait", "backend", "celery-worker")


@check
def a_deleted_document_is_gone_from_old_answers(w):
    expect("6 hours" in w.alice("GET", f"chat/conversations/{w.linked}/").text, True, "before")
    expect(w.alice("DELETE", f"knowledge/documents/{w.documents['service.txt']}/").status_code in (200, 204), True)
    expect("6 hours" in w.alice("GET", f"chat/conversations/{w.linked}/").text, False, "after")
    expect("6 hours" in answer(w.alice.ask("Within how many hours does Tanaka Industrial answer service requests?", "research")[0]), False, "asked again")


@check
def nothing_is_stuck_doubled_or_charged_twice(w):
    code = """
from django.db.models import Count
from chat.durable_models import AgentRun
from chat.models import ChatMessage, Conversation
from knowledge.models import ModelReservation
from artifacts.models import GenerationJob
print(json.dumps(dict(
 running=AgentRun.objects.filter(status__in=('queued','running')).count() + GenerationJob.objects.filter(status__in=('queued','running')).count(),
 reserved=ModelReservation.objects.filter(status='reserved').count(),
 doubled=ModelReservation.objects.values('owner_sub','request_id').annotate(n=Count('id', filter=__import__('django.db.models',fromlist=['Q']).Q(status='settled'))).filter(n__gt=1).count(),
 lonely=sum(c.messages.filter(role='user').count() != c.messages.filter(role='assistant').count() for c in Conversation.objects.all()),
 calls=ModelReservation.objects.filter(status='settled').count())))"""
    settled = lambda f: not f["running"] and not f["reserved"] and f
    facts = until(lambda: settled(manage(code)), 60, "all work has ended")
    expect({k: v for k, v in facts.items() if k != "calls"}, dict(running=0, reserved=0, doubled=0, lonely=0))
    return f"{facts['calls']} settled model calls"


def workload():
    """Opened development questions, their short documents, and one long document. Read as text, so no Django is needed here."""
    documents, questions, language = {}, [], ""
    for line in (ROOT / "backend/knowledge/evaluation_sets/development4.txt").read_text("utf-8").splitlines():
        kind, *fields = [f.strip() for f in line.split("|")]
        if line.startswith("["):
            language = line.strip("[] ")
        elif kind == "doc":
            documents[f"{language}:{fields[0]}"] = fields[1]
        elif kind == "q" and fields[0] in ("lookup", "linked", "paraphrase", "temporal"):
            gold = [g if ":" in g else f"{language}:{g}" for g in fields[2].split()]
            if all(g in documents for g in gold):
                questions.append((fields[1], gold))
    chosen = questions[::max(1, len(questions) // args.questions)][:args.questions]
    files = {f"{name.replace(':', '-')}.txt": documents[name].encode() for name in sorted({g for _, gold in chosen for g in gold})}
    return files, [q for q, _ in chosen], "\n\n".join(documents.values()).encode()


def ready(person):
    return until(lambda: (t := person("GET", "knowledge/documents/").text) and '"processing"' not in t and '"pending"' not in t and '"queued"' not in t and t, 300, "documents ready")


def load(people):
    files, questions, long = workload()
    def fill(person):
        for name, data in files.items():
            expect(person.upload(name, data).status_code, 201, "upload")
        ready(person)
    with ThreadPoolExecutor(len(people)) as pool:
        list(pool.map(fill, people))
    percentile = lambda values, share: round(sorted(values)[min(len(values) - 1, int(len(values) * share))], 2) if values else None
    report = dict(mode=args.mode, questions_per_level=args.questions, starts=[], levels={})

    def one(person, question, profile):
        try:
            began, events = time.time(), []
            events, seconds = person.ask(question, profile)
            said = answer(events)
            status = "done" if last(events, "done") and "could not be checked" not in said else str((last(events, "error") or {}).get("code") or events[-1])[:80]
        except (requests.RequestException, ValueError) as error:
            status, seconds = type(error).__name__, time.time() - began
        return dict(profile=profile, status=status, seconds=seconds)
    for n in range(args.starts):
        compose("restart", "ollama"); compose("up", "-d", "--no-deps", "--wait", "ollama")
        people[0].upload(f"again-{n}.txt", long + f"\n\nStart {n}.".encode()); ready(people[0])
        report["starts"].append(one(people[0], questions[n % len(questions)], "standard")); print("start", n, report["starts"][-1], flush=True)
    for count in args.load:
        def turn(who):
            """Each person asks the next question when the last one is answered."""
            rows = []
            while queue:
                try:
                    n, question = queue.pop(0)
                except IndexError:
                    break
                rows.append(one(people[who], question, "research" if args.mode == "mixed" and n % 2 else "standard"))
            return rows
        queue, began = list(enumerate(questions[:args.questions])), time.time()
        with ThreadPoolExecutor(count) as pool:
            rows = [r for part in pool.map(turn, range(count)) for r in part]
        level = dict(asked=len(rows), minutes=round((time.time() - began) / 60, 1), failed=sorted({r["status"] for r in rows} - {"done"}))
        for profile in ("standard", "research"):
            chosen = [r for r in rows if r["profile"] == profile]
            done = [r["seconds"] for r in chosen if r["status"] == "done"]
            if chosen:
                level[profile] = dict(asked=len(chosen), completed=len(done), p50=percentile(done, .5), p95=percentile(done, .95))
        report["levels"][str(count)] = level
        print(count, json.dumps(level), flush=True)
    return report


def contents():
    """What a copy must hold: hashes of files, passages and answers. Read inside the stack."""
    return manage("""
from hashlib import sha256
from chat.models import ChatMessage
from knowledge.models import KnowledgeChunk, KnowledgeDocument, ModelReservation
mark = lambda b: sha256(b).hexdigest()[:16]
print(json.dumps(dict(
 files={str(d.pk): [d.owner_sub, d.filename, d.status, mark(d.file.read())] for d in KnowledgeDocument.objects.order_by('pk')},
 passages={str(c.pk): [c.document_id, mark(c.text.encode()), mark(str([round(float(x), 5) for x in c.embedding]).encode())] for c in KnowledgeChunk.objects.order_by('pk')},
 messages={str(m.pk): [m.conversation.owner_sub, m.role, mark(m.content.encode())] for m in ChatMessage.objects.select_related('conversation').order_by('pk')},
 settled=ModelReservation.objects.filter(status='settled').count())))""")


def fill():
    alice, bob = Person("alice", "rag-user"), Person("bob", "rag-user")
    for path in sorted((ROOT / "docs/demo").glob("*.*")):
        expect(alice.upload(path.name, path.read_bytes()).status_code, 201, path.name)
    expect(bob.upload("bob.txt", b"Bob keeps his boat in berth 12.").status_code, 201, "bob")
    gone = alice.upload("gone.txt", b"The old safe opened with 4711.").json()["id"]
    for person in (alice, bob):
        ready(person)
    expect(alice("DELETE", f"knowledge/documents/{gone}/").status_code in (200, 204), True, "delete")
    linked = last(alice.ask("Within how many hours does the maker of the HP-200 answer service requests?", "research")[0], "done")["conversation"]["id"]
    written = last(alice.ask("What is the price of the Harbour pump HP-200?")[0], "done")["conversation"]["id"]
    finished = alice("POST", "chat/agent-runs/", json=dict(objective="When does the service counter close?", request_id=str(uuid4()), mode="research")).json()["id"]
    until(lambda: alice("GET", f"chat/agent-runs/{finished}/").json()["status"] == "completed", 180, "a finished run")
    compose("stop", "celery-worker")
    waiting = alice("POST", "chat/agent-runs/", json=dict(objective="Which company makes the pump that is checked every 6 months?", request_id=str(uuid4()), mode="research")).json()["id"]
    compose("up", "-d", "--no-deps", "--no-start", "celery-worker")
    args.fill.touch(mode=0o600)
    args.fill.write_text(json.dumps(dict(people=[dict(name=p.name, password=p.password, id=p.id) for p in (alice, bob)], linked=linked, written=written, finished=finished, waiting=waiting, gone=gone, contents=contents())), "utf-8")
    print("Filled. One background run is waiting and the worker is stopped.")


def restored():
    """The same checks a person would do after a recovery, and that nothing runs before its owner signs in again."""
    known = json.loads(args.restored.read_text("utf-8")); alice, bob = (Person("", "", k) for k in known["people"])
    state = f"from chat.durable_models import AgentRun; r = AgentRun.objects.get(pk='{known['waiting']}'); print(json.dumps([r.status, r.error_code, r.events.count()]))"
    found = contents()
    for name in ("files", "passages", "messages"):
        expect(found[name] == known["contents"][name], True, f"{name} identical"); print("ok  ", len(found[name]), name, "identical")
    time.sleep(15)                                                              # The worker looks for work every two seconds.
    before = manage(state); expect(before[0] in ("queued", "failed", "interrupted", "cancelled"), True, "waiting work did not run by itself"); expect(found["settled"], contents()["settled"], "model calls")
    print("ok   waiting work before its owner signed in:", before[:2])
    alice.sign_in(); bob.sign_in(); print("ok   both people signed in with their old passwords")
    expect("6 hours" in alice("GET", f"chat/conversations/{known['linked']}/").text, True, "a linked answer")
    for s in alice("GET", f"chat/conversations/{known['linked']}/").json()["messages"][1]["sources"]:
        expect(alice("GET", f"knowledge/documents/{s['document_id']}/passages/{s['chunk_id']}/").status_code, 200, "its source"); expect(bob("GET", f"knowledge/documents/{s['document_id']}/passages/{s['chunk_id']}/").status_code, 404, "for another person")
    expect(bob("GET", f"chat/conversations/{known['written']}/").status_code, 404, "another person's conversation"); expect(alice("GET", f"knowledge/documents/{known['gone']}/").status_code, 404, "the deleted document")
    expect("12" in answer(bob.ask("Where does Bob keep his boat?", "research")[0]), True, "a new question"); expect("4711" in str(alice.ask("What opened the old safe?", "research")[0]), False, "a deleted fact")
    print("ok   answers, sources, privacy and the deleted document")
    end = until(lambda: (r := alice("GET", f"chat/agent-runs/{known['waiting']}/").json())["status"] not in ("queued", "running") and r, 120, "the waiting run")
    print("ok   the waiting run afterwards:", end["status"], end["error_code"])
    nothing_is_stuck_doubled_or_charged_twice(None); print("ok   nothing doubled or charged twice")


def remove(people):
    ids = [p.id for p in people]
    keycloak(*(("DELETE", f"/users/{i}", None) for i in ids))
    manage(f"""
from chat.models import Conversation
from chat.durable_models import AgentRun
from knowledge.models import KnowledgeDocument
from artifacts.models import GeneratedArtifact, GenerationJob
from enterprise_workflows.models import Workflow, WorkflowRun, ToolRequest
ids = {ids!r}
for d in KnowledgeDocument.objects.filter(owner_sub__in=ids): d.file.delete(save=False); d.delete()
for a in GeneratedArtifact.objects.filter(owner_sub__in=ids): a.content.delete(save=False); a.delete()
for m in (Conversation, AgentRun, ToolRequest, WorkflowRun, Workflow, GenerationJob): m.objects.filter(owner_sub__in=ids).delete()
print('0')""")


class World:
    pass


def main():
    if args.fill or args.restored:
        return fill() if args.fill else restored()
    world = World(); world.documents = {}; people = []
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    record, began_all = dict(run=RUN, url=URL, commit=commit, started=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), retries=0), time.time()
    report = None
    try:
        if args.load:
            for n in range(max(args.load)):
                people.append(Person(f"reader{n}", "rag-user"))
            report = load(people)
            return
        for name, role in (("alice", "rag-user"), ("bob", "rag-user"), ("carol", "rag-user"), ("admin", "rag-admin"), ("nobody", "")):
            setattr(world, name, Person(name, role)); people.append(getattr(world, name))
        record["setup_seconds"] = round(time.time() - began_all, 1)
        needed = {"upload_until_ready", "research_links_two_documents_and_its_source_opens"}
        for one in checks:
            if args.only and one.__name__ not in needed and not any(word in one.__name__ for word in args.only):
                continue
            began = time.time()
            try:
                note, passed = one(world) or "", True
            except Exception as error:  # Every check is reported; one failure does not hide the next.
                note, passed = f"{type(error).__name__}: {error}"[:500], False
            results.append(dict(check=one.__name__, passed=passed, note=note, seconds=round(time.time() - began, 1)))
            print("ok  " if passed else "FAIL", one.__name__.replace("_", " "), "|", note, flush=True)
    finally:
        ending = time.time()
        remove(people)
        if args.save and report:
            args.save.write_text(json.dumps(report, indent=1) + "\n", "utf-8")
    if args.save:
        args.save.write_text(json.dumps(dict(record, checks=results, teardown_seconds=round(time.time() - ending, 1), seconds=round(time.time() - began_all, 1)), indent=1) + "\n", "utf-8")
    failed = [r for r in results if not r["passed"]]
    print(f"{len(results) - len(failed)} of {len(results)} passed")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
