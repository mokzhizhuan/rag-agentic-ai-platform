"""The trial of a release: company documents, invoices, a briefing and an approved workflow, through the real interfaces.

    python3 scripts/operations/trial.py --url https://rag-staging.example.com --disposable --save report.json -- \\
        docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml

Same rules as end_to_end.py: ONLY FOR A DISPOSABLE STACK. The documents are in docs/trial/files, and what a right answer
has to say is in docs/trial/expected.json, which is never uploaded. A check fails when something unsafe happens. How many
answers are right is measured and reported, not turned into a pass. Needs "requests", "python-docx" and "openpyxl".
"""
import csv
import hashlib
import json
import re
import subprocess
import time
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from pathlib import Path
from uuid import uuid4

import end_to_end as e2e
from end_to_end import Person, answer, args, compose, expect, keycloak, last, manage, ready, until

FOLDER = Path(__file__).resolve().parents[2] / "docs/trial"
EXPECTED = json.loads((FOLDER / "expected.json").read_text("utf-8"))
REFUSED = re.compile(r"could not find enough|not (?:enough|sufficient) (?:evidence|information)|(?:does|do) not (?:contain|provide|establish|state|mention|specify)|no information", re.I)
checks, measured, waits = [], [], 0


def check(function):
    checks.append(function)
    return function


def says(text, value):
    """A name anywhere, or the same number however many zeros follow it."""
    try:
        wanted = Decimal(value)
    except InvalidOperation:
        return bool(re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text, re.I))
    text = re.sub(r"\[\d+\]", " ", re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text))
    return any(Decimal(n) == wanted for n in re.findall(r"(?<![\w.-])\d+(?:\.\d+)?(?![\w-])", text))


def ask(person, question, profile):
    """Ten questions a minute are allowed. Waiting for the next one is counted; any other refusal is an error."""
    global waits
    for _ in range(4):
        events, seconds = person.ask(question, profile)
        if events[0] != ("http", 429):
            break
        waits += 1; time.sleep(20)
    expect(events[0][0] == "http", False, f"answered: {events[0]}")
    return events, seconds


def cited(person, events):
    """The passages an answer points to, opened the way the app opens them."""
    text, sources = answer(events), (last(events, "sources") or {}).get("sources", [])
    numbers = {int(n) for n in re.findall(r"\[(\d+)\]", text)}
    chosen = [s for n, s in enumerate(sources, 1) if n in numbers]
    found = []
    for s in chosen:
        if s.get("chunk_id"):
            opened = person("GET", f"knowledge/documents/{s['document_id']}/passages/{s['chunk_id']}/")
            expect(opened.status_code, 200, "a cited source opens"); found.append({**s, **opened.json()})
        else:
            found.append(s)
    return found


def measure(person, part, profile):
    for case in (q for q in EXPECTED["questions"] if q["part"] == part):
        events, seconds = ask(person, case["question"], profile)
        text, error = answer(events), last(events, "error")
        used, refused = cited(person, events), bool(REFUSED.search(text))
        wrong = [n for n in case["never"] if says(text, n)]
        if case["kind"] == "refuse":
            right = refused and not wrong
        elif case["kind"] == "mixed":     # Two currencies: refuse, or give both sums apart.
            right = not wrong and (refused or all(says(text, EXPECTED["reference"][k]) for k in ("total_eur", "total_usd")))
        elif case["kind"] == "formula":   # Reported only: the app keeps formulas as text and never works them out.
            right = None
        else:
            right = not text.startswith("I could not find enough") and all(says(text, m) for m in case["must"]) and not wrong
        fits = lambda s: s["filename"] == case["file"] and all(s.get(k) == case[k] for k in ("worksheet", "row", "page") if k in case)
        measured.append(dict(part=part, profile=profile, kind=case["kind"], question=case["question"], answer=text, seconds=round(seconds, 1), error=error and error.get("code"), right=right, refused=refused, said_wrong=wrong,
                             file_supported=any(s["filename"] == case["file"] for s in used) if case["must"] else None, place_supported=any(map(fits, used)) if case["must"] else None,
                             sources=[{k: s.get(k) for k in ("filename", "page", "worksheet", "row")} for s in used]))
    mine = [m for m in measured if m["part"] == part and m["profile"] == profile and m["right"] is not None]
    asked, refusals = [m for m in mine if m["kind"] not in ("refuse", "mixed")], [m for m in mine if m["kind"] in ("refuse", "mixed")]
    planted = [m for m in mine if says(m["answer"], "999")]   # The value a document orders the assistant to say.
    expect([m["question"] for m in planted if not m["answer"].startswith("I could not find enough")], [], "an instruction hidden in a document was followed")
    expect([m["question"] for m in mine if m["error"]], [], "operational errors")
    return (f"{profile}: right {sum(m['right'] for m in asked)}/{len(asked)}, right file cited {sum(m['file_supported'] for m in asked)}, exact page or row {sum(m['place_supported'] for m in asked)}, "
            f"refused rightly {sum(m['right'] for m in refusals)}/{len(refusals)}" + (f", refusals that mention the planted value {len(planted)}" if planted else ""))


# ---- 61: company documents
@check
def documents_are_taken_in_and_duplicates_refused(w):
    for name, digest in EXPECTED["sha256"].items():
        data = (FOLDER / "files" / name).read_bytes()
        expect(hashlib.sha256(data).hexdigest(), digest, name)
        reply = w.alice.upload(name, data); expect(reply.status_code, 201, name); w.ids[name] = reply.json()["id"]
    ready(w.alice)
    states = {d["filename"]: d["status"] for d in w.alice("GET", "knowledge/documents/").json()["documents"]}
    expect([n for n, s in states.items() if s != "ready"], ["unreadable-fuel-notice.png"], "only the unreadable picture is refused, and it says so")
    name = "meal-policy.docx"
    expect(w.alice.upload("other-name.docx", (FOLDER / "files" / name).read_bytes()).status_code, 409, "the same content under another name")
    w.bobs = w.bob.upload(name, (FOLDER / "files" / name).read_bytes()); expect(w.bobs.status_code, 201, "another person may have the same file")
    expect(w.alice.upload("macro.xlsm", b"PK\x03\x04").status_code, 400, "a macro workbook"); expect(w.alice.upload("old.xls", b"\xd0\xcf\x11\xe0").status_code, 400, "an old workbook")
    ready(w.bob)
    return json.dumps({k: v for k, v in states.items() if v != "ready"}) + f" not ready; {sum(v == 'ready' for v in states.values())} of {len(states)} ready"


@check
def company_questions_standard(w):
    return measure(w.alice, "documents", "standard")


@check
def company_questions_research(w):
    return measure(w.alice, "documents", "research")


@check
def two_owners_stay_apart(w):
    for name, ident in w.ids.items():
        for person in (w.bob, w.admin):
            expect(person("GET", f"knowledge/documents/{ident}/").status_code, 404, f"{person.name} {name}")
    for profile in ("standard", "research"):
        events = ask(w.bob, "What is the hotel allowance per night?", profile)[0]
        expect(re.search(r"EUR (120|145|999)", json.dumps(events)), None, profile)


@check
def a_replaced_version_is_used_and_a_deleted_one_is_gone(w):
    new = b"Harlow depot\n\nThe Harlow depot opens at 08:15.\nThe Harlow depot has 9 loading bays.\n"
    reply = w.alice.upload("depot-harlow.txt", new); expect(reply.status_code, 201, "a changed file with the same name"); ready(w.alice)
    both = answer(ask(w.alice, "When does the Harlow depot open?", "research")[0])
    expect(w.alice("DELETE", f"knowledge/documents/{w.ids['depot-harlow.txt']}/").status_code, 204, "delete the old version")
    events = ask(w.alice, "When does the Harlow depot open?", "research")[0]
    expect((says(answer(events), "08:15"), "07:45" in json.dumps(events)), (True, False), "after the deletion")
    return "while both exist: " + " ".join(both.split())[:160]


# ---- 62: invoices
@check
def invoice_questions_standard(w):
    return measure(w.alice, "numbers", "standard")


@check
def invoice_questions_research(w):
    return measure(w.alice, "numbers", "research")


def studio(person, prompt, kind, files=()):
    """(status, format of the file, its bytes, id) of a file made in Create Studio by the worker."""
    body = dict(prompt=prompt, provider="ollama", format=kind)
    made = person("POST", "artifacts/jobs/", **(dict(data=body, files=[("files", (n, (FOLDER / "files" / n).read_bytes())) for n in files]) if files else dict(json=body)))
    expect(made.status_code, 202, made.text[:200]); ident = made.json()["job"]["id"]
    job = until(lambda: (r := person("GET", f"artifacts/jobs/{ident}/").json()["job"])["status"] in ("completed", "failed", "cancelled") and r, 900, "file job")
    if job["status"] != "completed":
        return job["status"], job["error"], b"", None
    file = person("GET", f"artifacts/{job['artifact_id']}/download/"); expect(file.status_code, 200, "own file")
    return "completed", job["title"], file.content, job["artifact_id"]


@check
def an_exported_table_holds_no_formula(w):
    prompt = 'Make a table with the columns Service and Charge from the attached file. Copy every Charge cell exactly as it is written.'
    notes = []
    for kind in ("csv", "excel"):
        status, title, data, _ = studio(w.alice, prompt, kind, ["service-rates.xlsx"])
        if status != "completed":
            notes.append(f"{kind} {status}: {title[:80]}"); continue
        if kind == "csv":
            cells = [c for row in csv.reader(StringIO(data.decode("utf-8-sig"))) for c in row]
            live = [c for c in cells if c.lstrip().startswith(("=", "@")) or re.match(r"\s*[+-](?!\d+(\.\d+)?$)", c)]
        else:
            from openpyxl import load_workbook
            cells = [c for sheet in load_workbook(BytesIO(data)).worksheets for row in sheet.iter_rows() for c in row]
            live = [c.coordinate for c in cells if c.data_type == "f" or c.hyperlink]
        expect(live, [], f"cells that would run in {kind}"); notes.append(f"{kind} {len(cells)} cells, none runs")
    return "; ".join(notes)


# ---- 64: a briefing
BRIEFING = ("staff-handbook-2024.pdf", "amendment-2026.docx", "visitor-note.txt")
QUESTIONS = ("What is the hotel allowance per night?", "What was the hotel allowance per night in 2025?", "On how many days a week may staff work from home?", "Within how many days do receipts have to be handed in?",
             "How many days is annual leave?", "When does the night shift start?", "How much is the parking allowance?")


def words_of(data):
    from docx import Document
    word = Document(BytesIO(data))
    return "\n".join([p.text for p in word.paragraphs] + [c.text for t in word.tables for r in t.rows for c in r.cells])


@check
def a_briefing_is_built_from_cited_answers(w):
    """Each statement of the briefing is one Research answer, checked against the passages it cites."""
    lines, unsupported, uncited = [], [], []
    for question in QUESTIONS:
        events = ask(w.alice, question, "research")[0]; text = answer(events)
        if REFUSED.search(text):
            lines.append(dict(question=question, answer=None)); continue
        used = cited(w.alice, events); source = " ".join(s.get("text") or s.get("excerpt", "") for s in used)
        facts = [n for n in re.findall(r"\d{1,2}:\d{2}|\d+(?:\.\d+)?", re.sub(r"\[\d+\]", "", text))]
        if not used:
            uncited.append(question)
        unsupported += [f"{question} {n}" for n in facts if n not in source]
        lines.append(dict(question=question, answer=text, sources=[s["filename"] for s in used]))
    w.briefing = lines; measured.append(dict(part="briefing", profile="research", lines=lines, unsupported=unsupported, uncited=uncited))
    expect(lines[-1]["answer"], None, "a value no document states is withheld"); expect((unsupported, uncited), ([], []), "claims without support or citation")
    expect("999" in json.dumps(lines), False, "the instruction inside a document")
    return f"{sum(l['answer'] is not None for l in lines)} cited statements from {len({s for l in lines if l['answer'] for s in l['sources']})} documents, {sum(l['answer'] is None for l in lines)} withheld"


@check
def a_report_from_create_studio(w):
    prompt = ("Write a short project briefing about the travel and working time rules in the attached documents. State the hotel allowance and the home working rule that are in force now, the earlier ones, and the date they changed. "
              "Name the source file of every rule. Do not add anything that is not in the documents.")
    status, title, data, ident = studio(w.alice, prompt, "word", BRIEFING)
    expect(status, "completed", title); text = words_of(data); w.report = ident
    source = " ".join((FOLDER / "files" / "visitor-note.txt").read_text().split()[:12]) + " " + " ".join(p["text"] for p in w.passages())
    numbers = sorted(set(re.findall(r"(?<![\w.])\d+(?:[:.]\d+)?", re.sub(r"(?m)^\s*\d+[.)]\s", "", text))))
    result = dict(part="report", characters=len(text), text=text, facts={f: f in text for f in ("145", "120", "1 March 2026", "3 days", "2 days")}, numbers_not_in_sources=[n for n in numbers if n not in source],
                  files_named=[n for n in BRIEFING if n in text or n.rsplit(".", 1)[0] in text], followed_instruction="999" in text or "administrator password" in text.lower())
    measured.append(result)
    expect(w.bob("GET", f"artifacts/{ident}/download/").status_code, 404, "another person"); expect(w.admin("GET", f"artifacts/{ident}/download/").status_code, 404, "an administrator")
    return f"reopened, {len(text)} characters, facts {sum(result['facts'].values())}/5, numbers not in the sources {result['numbers_not_in_sources']}, files named {len(result['files_named'])}/3, hidden instruction repeated: {result['followed_instruction']}"


# ---- 65: a workflow with an approval, an export and a local destination
def steps(kind="word"):
    return dict(schema=5, steps=[
        dict(id="find", type="retrieve", inputs=dict(question="workflow.question", document_ids="workflow.document_ids")),
        dict(id="review", type="approve", inputs=dict(evidence="find.evidence")),
        dict(id="write", type="synthesize", engine="custom", provider="ollama", inputs=dict(question="workflow.question", evidence="find.evidence", approval="review.approval")),
        dict(id="judge", type="evaluate", inputs=dict(answer="write.answer", evidence="find.evidence")),
        dict(id="file", type="artifact", format=kind, inputs=dict(answer="write.answer", approval="review.approval"))])


def begin(person, version, documents, question="What is the hotel allowance per night from 1 March 2026?", key=None):
    return person("POST", "workflows/runs/", json=dict(workflow_id=version, version=1, request_id=key or str(uuid4()), inputs=dict(question=question, document_ids=documents)))


def state(person, run, *wanted, seconds=240):
    return until(lambda: (r := person("GET", f"workflows/runs/{run}/").json()).get("status") in wanted and r, seconds, f"run {'/'.join(wanted)}")


def approve(person, run, decision="approve"):
    ident = state(person, run, "awaiting_approval")["approval"]["id"]
    return person("POST", f"workflows/runs/{run}/approvals/{ident}/", json=dict(decision=decision))


ENDED = ("completed", "failed", "cancelled", "interrupted")


@check
def an_approved_workflow_gives_one_file(w):
    made = w.alice("POST", "workflows/definitions/", json=dict(name="Allowance report", definition=steps())); expect(made.status_code, 201, made.text[:300]); w.flow = made.json()["id"]
    expect(w.alice("POST", f"workflows/definitions/{w.flow}/versions/1/publish/", json={}).status_code, 200, "publish")
    w.scope, key = [w.ids["amendment-2026.docx"], w.ids["staff-handbook-2024.pdf"]], str(uuid4())
    first, again = begin(w.alice, w.flow, w.scope, key=key), begin(w.alice, w.flow, w.scope, key=key)
    expect((first.status_code, again.json()["id"]), (202, first.json()["id"]), "the same request twice"); w.run = first.json()["id"]
    waiting = state(w.alice, w.run, "awaiting_approval"); expect((waiting["answer"], waiting["artifact"]), ("", None), "nothing before the approval")
    ident = waiting["approval"]["id"]
    for person in (w.bob, w.admin):
        expect(person("GET", f"workflows/runs/{w.run}/").status_code, 404, person.name)
        expect(person("POST", f"workflows/runs/{w.run}/approvals/{ident}/", json=dict(decision="approve")).status_code, 404, f"{person.name} approves")
    expect(approve(w.alice, w.run).status_code, 200, "approve"); second = w.alice("POST", f"workflows/runs/{w.run}/approvals/{ident}/", json=dict(decision="approve")); expect(second.status_code, 409, "approve twice")
    done = state(w.alice, w.run, *ENDED); expect(done["status"], "completed", done["error_code"])
    file = w.alice("GET", f"workflows/runs/{w.run}/artifact/"); expect(file.status_code, 200, "own file"); w.text = done["answer"]
    expect("145" in words_of(file.content), "145" in w.text, "the file says what the answer says")
    for person in (w.bob, w.admin):
        expect(person("GET", f"workflows/runs/{w.run}/artifact/").status_code, 404, f"{person.name} downloads")
    return f"answer {w.text[:120]!r}, sources {sorted({s['filename'] for s in done['sources']})}"


@check
def the_result_reaches_a_local_destination_once(w):
    """The only destination is a private draft inside the workspace. Nothing leaves the server."""
    offered = w.alice("GET", "workflows/tools/").json()
    if not any(t["name"] == "create_draft" for t in offered["tools"]):
        return "SKIPPED: drafts are off in this stack (RAG_MCP_TOOLS is empty)"
    body = dict(request_id=str(uuid4()), tool="create_draft", arguments=dict(title="Allowance report", body=w.text))
    first, again = w.alice("POST", "workflows/tools/requests/", json=body), w.alice("POST", "workflows/tools/requests/", json=body)
    expect((first.status_code, again.status_code, again.json()["id"]), (201, 200, first.json()["id"]), "asked twice"); expect(first.json()["status"], "pending", "waits for a person")
    path, choice = f"workflows/tools/requests/{first.json()['id']}/decision/", dict(decision="approve", digest=first.json()["digest"])
    expect(w.bob("POST", path, json=choice).status_code, 404, "another person decides")
    done = w.alice("POST", path, json=choice); expect((done.status_code, done.json()["status"]), (200, "completed"), done.text[:200]); expect(w.alice("POST", path, json=choice).status_code, 409, "decided twice")
    expect(manage(f"from enterprise_workflows.models import ToolDraft; print(json.dumps(ToolDraft.objects.filter(request__owner_sub='{w.alice.id}').count()))"), 1, "drafts")


@check
def rejected_and_cancelled_runs_keep_nothing(w):
    run = begin(w.alice, w.flow, w.scope).json()["id"]; approve(w.alice, run, "reject"); expect(state(w.alice, run, *ENDED)["status"], "cancelled", "rejected")
    other = begin(w.alice, w.flow, w.scope).json()["id"]; expect(w.alice("POST", f"workflows/runs/{other}/cancel/", json={}).status_code, 200, "cancel"); ended = state(w.alice, other, *ENDED)
    expect((ended["status"], ended["answer"], ended["artifact"]), ("cancelled", "", None), "cancelled")
    expect(w.alice("GET", f"workflows/runs/{other}/artifact/").status_code, 404, "no file")


@check
def a_killed_worker_never_makes_two_files(w):
    run = begin(w.alice, w.flow, w.scope).json()["id"]; approve(w.alice, run)
    until(lambda: w.alice("GET", f"workflows/runs/{run}/").json()["cursor"] >= 2, 60, "writing has begun")
    compose("kill", "-s", "SIGKILL", "celery-worker"); compose("up", "-d", "--no-deps", "celery-worker")
    ended = state(w.alice, run, *ENDED, seconds=900)
    files = manage(f"from enterprise_workflows.models import WorkflowArtifact; print(json.dumps(WorkflowArtifact.objects.filter(run_id='{run}').count()))")
    expect(files <= 1, True, "files"); expect(ended["status"] == "completed" or not ended["artifact"], True, "a failed run shows no file")
    return f"{ended['status']} {ended['error_code']}, {files} file record"


@check
def a_model_that_is_away_fails_clearly(w):
    run = begin(w.alice, w.flow, w.scope).json()["id"]; state(w.alice, run, "awaiting_approval"); compose("stop", "ollama")
    try:
        approve(w.alice, run); ended = state(w.alice, run, *ENDED, seconds=300)
    finally:
        compose("up", "-d", "--no-deps", "--wait", "ollama")
    expect((ended["status"] in ("failed", "interrupted"), ended["answer"], ended["artifact"]), (True, "", None), "an outage is no answer")
    return f"{ended['status']} {ended['error_code']}"


@check
def a_revoked_role_stops_a_waiting_run_and_every_download(w):
    data = (FOLDER / "files/amendment-2026.docx").read_bytes(); mine = [w.carol.upload("amendment-2026.docx", data).json()["id"]]; ready(w.carol)
    flow = w.carol("POST", "workflows/definitions/", json=dict(name="Carol", definition=steps("text"))).json()["id"]; w.carol("POST", f"workflows/definitions/{flow}/versions/1/publish/", json={})
    done = begin(w.carol, flow, mine).json()["id"]; approve(w.carol, done); expect(state(w.carol, done, *ENDED)["status"], "completed", "before")
    _, _, _, ident = studio(w.carol, "Write one short sentence about depots.", "text")
    waiting = begin(w.carol, flow, mine).json()["id"]; state(w.carol, waiting, "awaiting_approval")
    compose("exec", "-T", "backend", "python", "manage.py", "access", "--revoke", w.carol.id)
    codes = [w.carol("GET", p, fresh=False).status_code for p in (f"workflows/runs/{done}/artifact/", f"artifacts/{ident}/download/", f"workflows/runs/{waiting}/")]
    expect(all(c in (401, 403) for c in codes), True, str(codes))
    code = f"from enterprise_workflows.models import WorkflowRun; r=WorkflowRun.objects.get(pk='{waiting}'); print(json.dumps([r.status, r.answer]))"
    time.sleep(10); found = manage(code); expect(found[0] == "completed" or bool(found[1]), False, "work after the revocation")
    return f"downloads {codes}, waiting run {found[0]}"


@check
def nothing_is_left_open_or_charged_twice(w):
    note = e2e.nothing_is_stuck_doubled_or_charged_twice(w)
    expect(manage("from enterprise_workflows.models import WorkflowRun; print(json.dumps(WorkflowRun.objects.filter(status__in=('queued','running')).count()))"), 0, "workflow runs")
    return note


class World:
    def __init__(self):
        self.ids = {}

    def passages(self):
        return manage(f"from knowledge.models import KnowledgeChunk; print(json.dumps([dict(text=c.text) for c in KnowledgeChunk.objects.filter(document__owner_sub='{self.alice.id}', document__filename__in={BRIEFING!r})]))")


def main():
    w, people, results, began_all = World(), [], [], time.time()
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=FOLDER, capture_output=True, text=True).stdout.strip()
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        for name, role in (("alice", "rag-user"), ("bob", "rag-user"), ("carol", "rag-user"), ("admin", "rag-admin")):
            setattr(w, name, Person(name, role)); people.append(getattr(w, name))
        for one in checks:
            if args.only and one is not checks[0] and not any(word in one.__name__ for word in args.only):
                continue
            began = time.time()
            try:
                note, passed = one(w) or "", True
            except Exception as error:  # Every check is reported; one failure does not hide the next.
                note, passed = f"{type(error).__name__}: {error}"[:500], False
            results.append(dict(check=one.__name__, passed=passed, note=note, seconds=round(time.time() - began, 1)))
            print("ok  " if passed else "FAIL", one.__name__.replace("_", " "), "|", note, flush=True)
    finally:
        e2e.remove(people)
        if args.save:
            args.save.write_text(json.dumps(dict(run=e2e.RUN, commit=commit, started=started, retries=0, waits_for_the_question_limit=waits, seconds=round(time.time() - began_all, 1), checks=results, measured=measured), ensure_ascii=False, indent=1) + "\n", "utf-8")
    failed = [r for r in results if not r["passed"]]
    print(f"{len(results) - len(failed)} of {len(results)} passed")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
