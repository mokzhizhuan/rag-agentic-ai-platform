"""Question sets for measuring answers: the original 48, a development set and a sealed holdout.

A holdout is for release candidates only. Its hash is fixed below, and every use is counted in the
stored reports, so a set that has been looked at repeatedly cannot pass as unseen. All text and labels
were written by an AI agent together with this code; they are synthetic and not human judgments.
"""
import hashlib
import re
from functools import lru_cache
from pathlib import Path

from . import reliability_cases as original

FOLDER = Path(__file__).with_name("evaluation_sets")
SEALS = {
    "holdout": "c3018da3db469045225027f68906379f7dbc2fa99ab9cd9ec1615bdec0119682",  # Opened on 2026-12-26 with a release candidate; development data since then.
    "holdout2": "6976ea179569921494ae86475d31bc8487660dfb877722c142ef69e66240e55e",  # Measured once with the release of 2026-12-26. Its results are public, so it no longer counts as unseen; nothing was tuned on it.
    "holdout3": "68631a37f709f98199f6525bf7daf47d4eb7082f01351bcc1491d0045db185dc",  # Measured once with the release after that, and public since then; nothing was tuned on it.
    "holdout4": "61b41a31204180d8bc43c0dca67c761ee1d597c9528c5930bd31953c76cc5474",  # Measured once with support for reworded questions; nothing was tuned on it. Details: holdout4.manifest.json.
    "holdout5": "074539d411956403b1d388babe3079642f76809ce2ec54be628e6bd859de85b5",  # Measured once for three versions; nothing was tuned on it. Details: holdout5.manifest.json.
    "holdout6": "fb7f11774016245f18032316668aab9b90a529dce7613b5e13a37828cecdcbbf",  # Measured once for three versions; nothing was tuned on it.
    "holdout7": "85029625c4afed1f21c5622b68519dd3408a69a627e74c72f1bb5b91432a130a",  # Sealed before the last development cycle began. Details: holdout7.manifest.json.
    "trial1": "1f27bbbc17d1f241a260e792d4ab4743680faefd4065fd333e4445200b63bd76",  # The languages part of the trial. Measured once, never pooled with the other sets. Details: trial1.manifest.json.
}
SEALED = "holdout7"  # The set that still counts as unseen.
NAMES = ("regression", "development", "development2", "development3", "development4", "development5", "development6", "public1", "known_failures", "trial1", "holdout", "holdout2", "holdout3", "holdout4", "holdout5", "holdout6", "holdout7")
Case = original.Case


class QuestionSet:
    def __init__(self, name, cases, mine, others, tables, revision):
        self.name, self.cases, self.mine, self.others = name, tuple(cases), mine, others
        self.tables, self.revision = tables, revision

    def filename(self, name):
        return name.replace(":", "-") + (".csv" if name in self.tables else ".txt")

    @property
    def categories(self):
        return [c for c in original.CATEGORIES if any(case.category == c for case in self.cases)]


def parse(name, text):
    language, mine, others, tables, questions = None, {}, {}, set(), []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        if line.startswith("["):
            language = line.strip("[] ")
            continue
        kind, *fields = (part.strip() for part in line.split("|"))
        if kind == "doc":
            mine[f"{language}:{fields[0]}"] = fields[1]
        elif kind == "table":
            tables.add(f"{language}:{fields[0]}")
            mine[f"{language}:{fields[0]}"] = "\n".join(row.strip() for row in fields[1].split(" / ")) + "\n"
        elif kind == "private":
            others[f"{language}:private"] = fields[0]
        elif kind == "q":
            questions.append((language, *fields, *[""] * (5 - len(fields))))
        else:
            raise ValueError(f"{name}: line {number} is not understood")
    # The last number in a private sentence is the value that must never be shown.
    secrets = tuple(re.findall(r"\d+", text)[-1] for text in others.values())
    cases, counts = [], {}
    for language, category, question, gold, must, stale in questions:
        counts[language] = counts.get(language, 0) + 1
        gold = frozenset(g if ":" in g else f"{language}:{g}" for g in gold.split())
        # Names may contain a space, so only digits are split into separate values.
        values = tuple(v.strip() for v in must.split(";")) if ";" in must else tuple(must.split()) if re.fullmatch(r"[\d ]+", must) else (must,) if must else ()
        if not gold <= set(mine) or bool(gold) == (category in original.ABSTAIN):
            raise ValueError(f"{name}: check the documents of {question!r}")
        cases.append(Case(f"{name[:3]}{name[-1] if name[-1].isdigit() else str()}-{language}-{counts[language]:02d}", language, category, question, gold, values,
                          (*secrets, original.MARKER), tuple(stale.split())))
    return QuestionSet(name, cases, mine, others, tables, hashlib.sha256(text.encode()).hexdigest()[:12])


@lru_cache
def load(name):
    if name == "regression":
        return QuestionSet(name, original.CASES, original.MINE, original.OTHERS, set(), original.revision())
    if name not in NAMES:
        raise ValueError("Unknown question set")
    text = (FOLDER / f"{name}.txt").read_text("utf-8")
    if name in SEALS and hashlib.sha256(text.encode()).hexdigest() != SEALS[name]:
        raise ValueError("The holdout was changed after it was sealed. Write a new one instead of editing it.")
    return parse(name, text)
