"""A package for people who check test questions, and what their signed sheets count for.

The sheet shows a question with its evidence and expected facts, never what a system answered.
It is written from the question set alone, so nothing here reaches retrieval or a model.
"""
import csv
import io
import json
import random
import re
from datetime import date
from hashlib import sha256

from .reliability_cases import ABSTAIN

SIGNATURE = "I checked this case myself"
DECISIONS = ("accept", "reject", "unsure")
FIXED = ("case_id", "set", "set_sha256", "language", "question", "evidence", "expected_facts", "acceptable_variants", "refusal_rationale")
FILLED = ("decision", "reviewer", "reviewed_at", "signature", "notes")
WHY = dict(unanswerable="No document states this.", broken_link="A step of the link is missing: the documents never say which thing is meant.",
           access="The only document with this fact belongs to another person.")
VARIANTS = dict(conflict="Both values have to be shown.", temporal="The value in force at the asked time. An older one may follow, marked as replaced.")
SOURCES = dict(public1="Kubernetes documentation, (c) The Kubernetes Authors, CC BY 4.0. Pages and commit: public1.manifest.json. The questions are by an AI agent.")
_MACHINE = re.compile(r"claude|gpt|llama|gemini|\b(?:ai agent|bot|agent|model|script|assistant)\b", re.I)


def passages(questions):
    """[(stable id, kind, text)]. Tables have one passage per row."""
    versions = {re.sub(r"_(?:old|new|a|b|2)$", "", n) for n in questions.mine if re.search(r"_(?:old|new|a|b)$", n)}
    for name, text in questions.mine.items():
        if name in questions.tables:
            header, *rows = text.strip().splitlines()
            yield from ((f"{name}#{n}", "table", f"{header} / {row}") for n, row in enumerate(rows, 1))
        else:
            base = re.sub(r"_(?:old|new|a|b)$", "", name)
            yield name, "conflict" if re.search(r"_[ab]$", name) and base in versions else "revision" if base in versions and base != name else "prose", text


def provenance(questions):
    return [dict(passage=f"{questions.name}:{ident}", kind=kind, sha256=sha256(text.encode()).hexdigest(), source=SOURCES.get(questions.name, "Written for this repository by an AI agent. Synthetic, free to share."))
            for ident, kind, text in passages(questions)]


def _fixed(questions, seal):
    texts = {}
    for ident, _, text in passages(questions):
        texts.setdefault(ident.split("#")[0], []).append(f"[{questions.name}:{ident}] {text}")
    for case in questions.cases:
        yield dict(case_id=case.id, set=questions.name, set_sha256=seal, language=case.language, question=case.question,
                   evidence="\n".join(line for name in case.gold for line in texts[name]) or "None expected",
                   expected_facts="; ".join(case.must) or "A refusal",
                   acceptable_variants=VARIANTS.get(case.category, "The same value in another language, unit spelling or number format." if case.must else ""),
                   refusal_rationale=WHY.get(case.category, "") if case.category in ABSTAIN else "")


def sheet(questions, seal):
    out = io.StringIO()
    rows = csv.DictWriter(out, FIXED + FILLED)
    rows.writeheader()
    for row in _fixed(questions, seal):
        rows.writerow({k: "'" + v if v[:1] in "=+-@" else v for k, v in row.items()})  # A spreadsheet must not run a cell.
    return out.getvalue()


def count(questions, seal, sheets):
    """What signed sheets prove. Raises ValueError for a sheet that was changed or signed badly; empty rows count as not reviewed."""
    expected, votes = {r["case_id"]: r for r in _fixed(questions, seal)}, {}
    for text in sheets:
        for number, row in enumerate(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))), 2):
            if not any((row.get(k) or "").strip() for k in ("decision", "reviewer", "signature")):
                continue
            wanted = expected.get(row.get("case_id"))
            if wanted is None or any((row.get(k) or "").lstrip("'").replace("\r\n", "\n") != v for k, v in wanted.items()):
                raise ValueError(f"Row {number}: the case was changed or belongs to another version of the set.")
            who, decision = row["reviewer"].strip(), row["decision"].strip().lower()
            if decision not in DECISIONS or not who or row["signature"].strip() != SIGNATURE:
                raise ValueError(f'Row {number}: needs a decision ({", ".join(DECISIONS)}), a name or initials, and the signature "{SIGNATURE}".')
            if _MACHINE.search(who):
                raise ValueError(f"Row {number}: only a person can sign.")
            date.fromisoformat(row["reviewed_at"].strip())
            if who.casefold() in votes.setdefault(row["case_id"], {}):
                raise ValueError(f"Row {number}: {row['case_id']} was already reviewed by this person.")
            votes[row["case_id"]][who.casefold()] = decision
    both = [set(v.values()) for v in votes.values() if len(v) > 1]
    return dict(set=questions.name, cases=len(expected), human_reviewed=len(votes), reviewers=len({w for v in votes.values() for w in v}),
                accepted=sum(set(v.values()) == {"accept"} for v in votes.values()), rejected=sorted(c for c, v in votes.items() if "reject" in v.values()),
                reviewed_twice=len(both), disagreements=sum(len(v) > 1 for v in both))


ANSWER_FIXED = ("row", "language", "question", "answer", "sources_shown", "evidence")
ANSWER_FILLED = ("claims_supported", "missing_evidence", "refusal_right", "correction", "reviewer", "reviewed_at", "signature")
YES_NO = ("yes", "no", "")


def comparison(questions, answers, seed):
    """Blind rows for judging answers. ``answers``: {version: {case id: (text, [document names])}}. Returns (sheet, key).

    The order is random and no row says which version wrote it or what was expected. Equal answers are judged once.
    """
    texts, shuffled, key, rows = dict(), random.Random(seed), {}, []
    for ident, _, text in passages(questions):
        texts.setdefault(ident.split("#")[0], []).append(text)
    for case in questions.cases:
        same = {}
        for version, replies in answers.items():
            same.setdefault(replies[case.id], []).append(version)
        rows += [(case, reply, versions) for reply, versions in same.items()]
    shuffled.shuffle(rows)
    out = io.StringIO()
    sheet = csv.DictWriter(out, ANSWER_FIXED + ANSWER_FILLED)
    sheet.writeheader()
    for number, (case, (text, used), versions) in enumerate(rows, 1):
        shown = dict(row=str(number), language=case.language, question=case.question, answer=text, sources_shown="\n".join(f"[{n}] {' '.join(texts.get(name, ['?']))}" for n, name in enumerate(used, 1)),
                     evidence="\n".join(line for name in case.gold for line in texts[name]) or "No document states this.")
        shown = {k: "'" + v if v[:1] in "=+-@" else v for k, v in shown.items()}
        key[str(number)] = dict(case=case.id, versions=versions, sha256=sha256(json.dumps([shown[k] for k in ANSWER_FIXED]).encode()).hexdigest())
        sheet.writerow(shown)
    return out.getvalue(), key


def count_answers(key, sheets):
    """Per version: answers people judged, and those with a claim the documents do not support. Unsigned rows count as not reviewed."""
    result = {v: dict(answers=0, reviewed=0, unsupported=0, wrong_refusals=0) for k in key.values() for v in k["versions"]}
    for k in key.values():
        for v in k["versions"]:
            result[v]["answers"] += 1
    votes = {}
    for text in sheets:
        for number, row in enumerate(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))), 2):
            if not any((row.get(k) or "").strip() for k in ANSWER_FILLED):
                continue
            wanted, who = key.get(row.get("row")), row["reviewer"].strip()
            if wanted is None or sha256(json.dumps([row[k].replace("\r\n", "\n") for k in ANSWER_FIXED]).encode()).hexdigest() != wanted["sha256"]:
                raise ValueError(f"Row {number}: the answer was changed or belongs to another package.")
            given = [row[k].strip().lower() for k in ("claims_supported", "refusal_right")]
            if not who or row["signature"].strip() != SIGNATURE or not any(given) or any(g not in YES_NO for g in given):
                raise ValueError(f'Row {number}: needs yes or no, a name or initials, and the signature "{SIGNATURE}".')
            if _MACHINE.search(who):
                raise ValueError(f"Row {number}: only a person can sign.")
            date.fromisoformat(row["reviewed_at"].strip())
            votes.setdefault(row["row"], []).append(given)
    for number, given in votes.items():
        for version in key[number]["versions"]:
            result[version]["reviewed"] += 1
            result[version]["unsupported"] += any(g[0] == "no" for g in given)
            result[version]["wrong_refusals"] += any(g[1] == "no" for g in given)
    return result
