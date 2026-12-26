"""Blind side-by-side review by people.

Each row shows two answers to one question as A and B, in an order drawn per question. Which
system wrote which is kept in a separate key file that reviewers must not see. Results are
reported as human only when a named person filled them in; agreement needs two of them.
"""
import csv
import io
import random
import re
from datetime import datetime, timezone

from .reliability import rate
from .reliability_sets import NAMES, load

SHOWN = ("case_id", "language", "question", "answer_a", "sources_a", "answer_b", "sources_b")
FILLED = ("reviewer", "role", "reviewed_at", "verdict_a", "verdict_b", "support_a", "support_b", "refusal_a", "refusal_b", "conflict_a", "conflict_b", "preferred", "notes")
CHOICES = dict(role=("review", "adjudication"), verdict=("correct", "partly", "wrong", "unsure"), support=("yes", "no", "none"),
               refusal=("right", "wrong", "none"), conflict=("shown", "missed", "none"), preferred=("a", "b", "same"))


def _safe(text):
    # A leading apostrophe stops a spreadsheet from running model text as a formula.
    return "'" + text if text[:1] in "=+-@\t\r" else text


def template(details, seed=None):
    """Return (CSV text, key). details holds one row per question for exactly two profiles."""
    profiles = sorted({r["profile"] for r in details})
    if len(profiles) != 2:
        raise ValueError("A side-by-side review needs answers from exactly two profiles.")
    questions = {c.id: c for name in NAMES for c in load(name).cases}
    rows = {(r["profile"], r["id"]): r for r in details}
    draw, key, out = random.Random(seed) if seed is not None else random.SystemRandom(), {}, io.StringIO()
    writer = csv.DictWriter(out, SHOWN + FILLED)
    writer.writeheader()
    for ident in sorted({r["id"] for r in details}):
        a, b = draw.sample(profiles, 2)
        if (a, ident) not in rows or (b, ident) not in rows:
            raise ValueError(f"{ident}: one of the two answers is missing.")
        key[ident] = dict(a=a, b=b)
        side = {f"{field}_{letter}": _safe(value) for letter, profile in (("a", a), ("b", b)) for field, value in
                (("answer", rows[profile, ident]["answer"]), ("sources", "\n".join(rows[profile, ident].get("sources", ()))))}
        writer.writerow(dict(case_id=ident, language=questions[ident].language, question=_safe(questions[ident].question), role="review", **side))
    return out.getvalue(), key


def read(texts, key):
    """Validated rows of one or more filled files. Untouched rows are counted, half-filled ones are refused."""
    done, waiting, seen = [], 0, set()
    for text in texts:
        reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
        if reader.fieldnames is None or set(reader.fieldnames) != set(SHOWN + FILLED):
            raise ValueError("Use the exported file without changing its columns.")
        for number, row in enumerate(reader, 2):
            given = {f: (row[f] or "").strip() for f in FILLED}
            if not any(v for f, v in given.items() if f not in ("role", "notes")):
                waiting += 1
                continue
            for field in FILLED:
                allowed = CHOICES.get(re.sub(r"_[ab]$", "", field))
                given[field] = given[field].lower() if allowed else given[field]
                if allowed and given[field] not in allowed:
                    raise ValueError(f"Row {number}: {field} must be one of {', '.join(allowed)}.")
            if row["case_id"] not in key or not given["reviewer"]:
                raise ValueError(f"Row {number}: check case_id and reviewer.")
            try:
                datetime.strptime(given["reviewed_at"], "%Y-%m-%d")
            except ValueError:
                raise ValueError(f"Row {number}: reviewed_at must look like 2026-01-31.") from None
            mark = row["case_id"], given["reviewer"].casefold(), given["role"]
            if mark in seen:
                raise ValueError(f"Row {number}: {given['reviewer']} already reviewed {row['case_id']}.")
            seen.add(mark)
            done.append(dict(given, case_id=row["case_id"], language=row["language"]))
    if not done:
        raise ValueError("No reviewed rows found.")
    return done, waiting


def kappa(pairs):
    """Cohen's kappa for two reviewers: agreement beyond what their habits alone would give."""
    n = len(pairs)
    labels = {x for pair in pairs for x in pair}
    agreed = sum(a == b for a, b in pairs) / n
    chance = sum(sum(a == l for a, _ in pairs) * sum(b == l for _, b in pairs) for l in labels) / n ** 2
    return round((agreed - chance) / (1 - chance), 3) if chance < 1 else None


def report(rows, waiting, key):
    """Results per system after undoing the blinding, plus agreement between independent people."""
    reviews = [r for r in rows if r["role"] == "review"]
    final = {r["case_id"]: r for r in rows if r["role"] == "adjudication"}
    people = sorted({r["reviewer"].casefold() for r in reviews})
    pairs, disputed = [], set()
    by_case = {}
    for r in reviews:
        by_case.setdefault(r["case_id"], []).append(r)
    for ident, group in by_case.items():
        for i, one in enumerate(group):
            for other in group[i + 1:]:
                for letter in "ab":
                    pairs.append((one[f"verdict_{letter}"], other[f"verdict_{letter}"]))
                    if pairs[-1][0] != pairs[-1][1]:
                        disputed.add(ident)
    # An adjudicated question counts once, with the final verdict; open disagreements are left out and listed.
    settled = [final.get(ident) or group[0] for ident, group in by_case.items() if ident in final or ident not in disputed]
    systems = {}
    for profile in sorted({p for sides in key.values() for p in sides.values()}):
        found = [(r, letter) for r in settled for letter in "ab" if key[r["case_id"]][letter] == profile]
        judged = [(r, l) for r, l in found if r[f"verdict_{l}"] != "unsure"]
        systems[profile] = dict(
            correct=rate(r[f"verdict_{l}"] == "correct" for r, l in judged),
            citations_supported=rate(r[f"support_{l}"] == "yes" for r, l in found if r[f"support_{l}"] != "none"),
            refusals_right=rate(r[f"refusal_{l}"] == "right" for r, l in found if r[f"refusal_{l}"] != "none"),
            conflicts_shown=rate(r[f"conflict_{l}"] == "shown" for r, l in found if r[f"conflict_{l}"] != "none"),
            preferred=rate(r["preferred"] == l for r, l in found if r["preferred"] != "same"))
    return dict(schema=2, kind="human", created=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                settings=dict(reviewers=len(people), labels="entered by people, blind to the system", questions=len(key)),
                excluded=dict(not_reviewed=waiting, open_disagreements=sorted(disputed - set(final))),
                agreement=dict(value=round(sum(a == b for a, b in pairs) / len(pairs), 4), kappa=kappa(pairs), n=len(pairs)) if pairs else None,
                systems=systems)
