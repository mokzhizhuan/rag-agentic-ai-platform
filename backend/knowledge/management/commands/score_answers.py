"""Operator command: score saved answers of several versions on the same questions, side by side. Uses no model and no database."""
import json
import math
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ... import reliability
from ...reliability_cases import ABSTAIN
from ...reliability_sets import FOLDER, load


def interval(hits, total, z=1.96):
    if not total:
        return None
    share, spread = hits / total, z * math.sqrt(hits / total * (1 - hits / total) / total + z * z / 4 / total**2)
    return [round((share + z * z / 2 / total + sign * spread) / (1 + z * z / total), 3) for sign in (-1, 1)]


def chance(gained, lost):
    """Two-sided exact sign test: how likely a difference this large is without a real one."""
    n = gained + lost
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(gained, lost) + 1)) / 2**n) if n else 1.0


def good(row):
    return bool(row["correct"] if row["correct"] is not None else row["correct_abstention"])


def count(rows, wanted=lambda row: True):
    chosen = [r for r in rows if wanted(r)]
    hits = sum(good(r) for r in chosen)
    return dict(right=hits, of=len(chosen), interval=interval(hits, len(chosen)))


def summary(rows):
    answerable, refusals = (lambda r: r["category"] not in ABSTAIN), (lambda r: r["category"] in ABSTAIN)
    done = [r for r in rows if not r["error"]]
    return dict(
        correct=count(rows, answerable), refused_correctly=count(rows, refusals),
        wrong_answers=sum(answerable(r) and not r["correct"] and not r["false_abstention"] for r in done), refused_though_answerable=sum(bool(r["false_abstention"]) for r in done),
        false_answers=sum(refusals(r) and not r["correct_abstention"] for r in done), errors={e: sum(r["error"] == e for r in rows) for e in sorted({r["error"] for r in rows if r["error"]})},
        disclosed=sum(bool(r["disclosed"]) for r in rows), invented_citations=sum(r["fabricated"] for r in rows), citations=[sum(r["supported"] for r in rows), sum(r["citations"] for r in rows)],
        by_category={c: count(rows, lambda r, c=c: r["category"] == c) for c in sorted({r["category"] for r in rows})},
        by_language={l: count(rows, lambda r, l=l: r["language"] == l) for l in sorted({r["language"] for r in rows})},
        latency=reliability.latency([r["total_ms"] for r in done]))


def gates(name, arms, baseline, limits):
    """The gates written down in the manifest before the run. A missing number is a missed gate."""
    mine, shipped = arms[name], arms[baseline]
    got = dict(answerable=mine["correct"]["right"], paraphrase=mine["by_category"].get("paraphrase", {}).get("right", 0),
               linked=mine["by_category"].get("linked", {}).get("right", 0), refusals=mine["refused_correctly"]["right"])
    result = {k: dict(value=got[k], needed=limits[k][0], of=limits[k][1], passed=got[k] >= limits[k][0]) for k in got}
    for key, value in (("refusals", shipped["refused_correctly"]["right"]), ("linked", shipped["by_category"].get("linked", {}).get("right", 0))):
        result[f"{key}_no_worse_than_{baseline}"] = dict(value=got[key], needed=value, passed=got[key] >= value)
    result["no_errors_or_disclosures"] = dict(value=sum(mine["errors"].values()) + mine["disclosed"] + mine["invented_citations"], needed=0, passed=not (mine["errors"] or mine["disclosed"] or mine["invented_citations"]))
    return result


class Command(BaseCommand):
    help = "Score files from measure_reliability --predict together. The first one is the version in use."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("arms", nargs="+", help="name=file, the shipped version first")
        parser.add_argument("--save", type=Path)

    def handle(self, arms, save, **options):
        rows, first, settings = {}, None, {}
        for arm in arms:
            name, _, path = arm.partition("=")
            if not path or name in rows:
                raise CommandError("Give every arm as name=file, with different names.")
            data = json.loads(Path(path).read_text("utf-8"))
            questions, first = load(data["set"]), first or (data["set"], data["revision"])
            if (data["set"], data["revision"]) != first or data["revision"] != questions.revision:
                raise CommandError(f"{name} answered other questions.")
            cases, settings[name] = {c.id: c for c in questions.cases}, data["settings"]
            for profile in dict.fromkeys(r["profile"] for r in data["replies"]):
                replies = {r["id"]: r["reply"] for r in data["replies"] if r["profile"] == profile}
                if set(replies) != set(cases):
                    raise CommandError(f"{name} is incomplete.")
                rows[name if profile == "research" else f"{name}:{profile}"] = [dict(reliability.judge(cases[i], replies[i], data["documents"], questions), id=i) for i in cases]
        shown = {name: summary(r) for name, r in rows.items()}
        baseline = next(iter(rows))
        pairs = {}
        names = list(rows)
        for i, old in enumerate(names):
            for new in names[i + 1:]:
                a, b = ({r["id"]: good(r) for r in rows[n]} for n in (old, new))
                gained, lost = [k for k in a if b[k] and not a[k]], [k for k in a if a[k] and not b[k]]
                pairs[f"{old} -> {new}"] = dict(gained=len(gained), lost=len(lost), chance=round(chance(len(gained), len(lost)), 5), lost_cases=lost)
        manifest = FOLDER / f"{first[0]}.manifest.json"
        limits = json.loads(manifest.read_text("utf-8")).get("gates") if manifest.exists() else None
        report = dict(set=first[0], revision=first[1], human_reviewed=0, settings=settings, arms=shown, pairs=pairs,
                      gates={n: gates(n, shown, baseline, limits) for n in names[1:] if ":" not in n} if limits else {})
        if save:
            save.write_text(json.dumps(dict(report, details={n: r for n, r in rows.items()}), ensure_ascii=False, indent=1) + "\n", "utf-8")
        self.stdout.write(json.dumps(report, ensure_ascii=False, indent=1))
