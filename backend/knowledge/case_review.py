"""A package for people who check test questions, and what their signed sheets count for.

The sheet shows a question with its evidence and expected facts, never what a system answered.
It is written from the question set alone, so nothing here reaches retrieval or a model.
"""
import csv
import io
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
    return [dict(passage=f"{questions.name}:{ident}", kind=kind, sha256=sha256(text.encode()).hexdigest(), source="Written for this repository by an AI agent. Synthetic, free to share.")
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
