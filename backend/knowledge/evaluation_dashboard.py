"""Run python -m knowledge.evaluation_dashboard for an offline HTML report."""
import argparse
import json
import math
import sys
import time
from html import escape
from pathlib import Path
from statistics import mean

from .benchmark_cases import DOCS
from .benchmark_suite import offline, report

MODES = ("baseline", "mmr", "fused", "reranked", "advanced")
METRICS = ("Recall", "Precision", "MRR", "nDCG")


def score(gold, files, k):
    if type(k) is not int or k not in (1, 2) or not gold:
        raise ValueError("Expected answerable case and k=1 or 2")
    seen, ranks = set(), []
    for rank, name in enumerate(files[:k], 1):
        label = DOCS[name][1]
        if label in gold and label not in seen:
            ranks.append(rank)
            seen.add(label)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(k, len(gold))))
    return (len(seen)/len(gold), len(seen)/k, 1/ranks[0] if ranks else 0,
            sum(1/math.log2(i+1) for i in ranks)/ideal)


def aggregate(rows, mode, k):
    scores = [score(r["gold"], r[mode]["files"], k) for r in rows if r["gold"]]
    unknown = [r for r in rows if not r["gold"]]
    result = dict(zip(METRICS, map(mean, zip(*scores))))
    if unknown:
        result["Abstention"] = mean(not r[mode]["files"] for r in unknown)
    return result


def regressions(current, previous, tolerance=0.02):
    def identity(data):
        return data["source"], [(r["language"], r["query"], sorted(r["gold"]))
                                for r in data["details"]]
    if identity(current) != identity(previous):
        raise ValueError("Different benchmark source or case set")
    issues = []
    for mode in MODES:
        for k in (1, 2):
            old = aggregate(previous["details"], mode, k)
            for key, value in aggregate(current["details"], mode, k).items():
                if old[key] - value > tolerance + 1e-12:
                    issues.append(f"{mode} {key}@{k} {old[key]:.1%} → {value:.1%}")
    return issues


def observe(route, provider, emit):
    """Wrap a gateway route. Supply a trusted event sink, e.g. a JSONL writer."""
    def call(prompt, limit):
        start = time.perf_counter()
        event = dict(route=route, ok=False)
        try:
            answer, incoming, outgoing = provider(prompt, limit)
            if (isinstance(answer, str) and answer.strip() and
                    all(type(n) is int and n >= 0 for n in (incoming, outgoing))
                    and outgoing <= limit):
                event.update(ok=True, input_tokens=incoming, output_tokens=outgoing)
            return answer, incoming, outgoing
        finally:
            event["ms"] = (time.perf_counter()-start)*1000
            try:
                emit(event)
            except Exception:
                import logging
                logging.getLogger(__name__).warning("Evaluation event unavailable")
    return call


def providers(events):
    grouped = {}
    for event in events:
        if (type(event["ok"]) is not bool or not math.isfinite(event["ms"])
                or event["ms"] < 0):
            raise ValueError("Invalid provider event")
        grouped.setdefault(event["route"], []).append(event)
    for route, group in grouped.items():
        latencies = sorted(e["ms"] for e in group)
        good = [e for e in group if e["ok"]]
        yield (route, len(group), f"{len(good)/len(group):.1%}",
               f'{latencies[math.ceil(.95*len(group))-1]:.1f}',
               sum(e["input_tokens"] for e in good), sum(e["output_tokens"] for e in good))


def table(headers, rows):
    def cells(tag, values):
        return "<tr>" + "".join(f"<{tag}>{escape(str(v))}</{tag}>" for v in values) + "</tr>"
    return ("<div><table><thead>" + cells("th", headers) + "</thead><tbody>" +
            "".join(cells("td", row) for row in rows) + "</tbody></table></div>")


def render(data, events=(), issues=None):
    rows = data["details"]
    html = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RAG Workspace | Evaluation</title><style>
body{margin:4% auto;padding:0 5%;max-width:980px;font:16px/1.55 system-ui;background:#f1f5f8;color:#163248}
h1{font-size:clamp(28px,5vw,46px);letter-spacing:-1px;margin:0}h2{margin:30px 0 8px}
b,summary{color:#00695f}div{overflow:auto;border-radius:12px;margin:12px 0}
table{width:100%;border-collapse:collapse;background:white;font-variant-numeric:tabular-nums}
td,th{padding:10px;text-align:right;border-bottom:1px solid #dae4ea;white-space:nowrap}
td:first-child,th:first-child{text-align:left}th{background:#15364c;color:white}
tr:hover{background:#d9f5ee}summary{cursor:pointer;padding:10px 0;font-weight:600}
</style><body><b>RAG WORKSPACE / EVALUATION</b><h1>Retrieval quality</h1>"""
    html += f'<p>{len(rows)} questions · {escape(data["source"])}</p>'
    html += "<h2>Regression check</h2>" + ("No previous report supplied." if issues is None else
            escape(" • ".join(issues) or "No overall metric dropped by more than 2 percentage points."))
    for k in (2, 1):
        html += f"<h2>Top {k} results</h2>"
        for group in ("all", "en", "zh", "ja", "ko", "cross"):
            subset = [r for r in rows if group in ("all", r["language"]) or
                      (group == "cross" and r["gold"] and r["language"] != "en"
                       and all(g.startswith("en") for g in r["gold"]))]
            if not any(r["gold"] for r in subset):
                continue
            values = []
            for mode in MODES:
                stats = aggregate(subset, mode, k)
                values.append([mode] + [f"{stats[key]:.1%}" if key in stats else "—"
                                        for key in (*METRICS, "Abstention")])
            block = table(["Method", *METRICS, "Abstention"], values)
            html += block if group == "all" else (
                f"<details><summary>{group.upper()} · {len(subset)} questions</summary>{block}</details>")
    html += ("<p>Each relevant fact earns credit once. Precision divides by K even for short lists. "
             "Only unanswerable questions count toward correct abstention. CROSS covers "
             "non-English queries targeting English facts.</p><h2>Provider attempts</h2>")
    stats = list(providers(events))
    html += (table(["Route", "Attempts", "Success", "P95 ms", "Input tokens", "Output tokens"], stats)
             + "Token totals cover successful attempts only." if stats else "No gateway events supplied.")
    differences = []
    for row in rows:
        if row["gold"]:
            a, b = [score(row["gold"], row[m]["files"], 2)[0] for m in ("baseline", "advanced")]
            if a != b:
                differences.append([row["query"], f"{a:.0%}", f"{b:.0%}"])
    return html + "<h2>Recall changes at K = 2</h2>" + (table(
        ["Question", "Baseline", "Advanced"], differences) if differences else "No changes.") + "</body></html>"


def main():
    parser = argparse.ArgumentParser()
    for name in ("input", "previous", "events", "save"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    data = json.loads(args.input.read_bytes() if args.input else
                      report(offline, "synthetic character similarity and token overlap"))
    issues = regressions(data, json.loads(args.previous.read_bytes())) if args.previous else None
    events = [json.loads(line) for line in args.events.read_bytes().splitlines() if line.strip()] if args.events else []
    html = render(data, events, issues)
    if args.save:
        args.save.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    sys.stdout.buffer.write(html.encode("utf8"))
    return 2 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
