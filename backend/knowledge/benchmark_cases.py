"""Small multilingual regression corpus. Each line is a separate document."""
ROWS = [
("en", "Returns close after 14 days.|Returns close after 14 days.|Returns require a receipt.|Delivery takes five days.|How many days until returns close?|What do returns require?|When do returns close and what do returns require?|How long does delivery take?|What is the CEO's name?"),
("zh", "退货期限为十四天。|退货期限为十四天。|退货需要收据。|配送需要五天。|退货期限是多少天？|退货需要什么凭证？|退货期限和退货需要的凭证是什么？|配送需要几天？|总裁叫什么名字？"),
("ja", "返品期限は十四日です。|返品期限は十四日です。|返品には領収書が必要です。|配送には五日かかります。|返品期限は何日ですか？|返品には何が必要ですか？|返品期限と返品に必要な書類は何ですか？|配送には何日かかりますか？|社長の名前は？"),
("ko", "반품 기한은 14일입니다.|반품 기한은 14일입니다.|반품에는 영수증이 필요합니다.|배송은 5일 걸립니다.|반품 기한은 며칠인가요?|반품에는 무엇이 필요합니까?|반품 기한과 반품에 필요한 서류는 무엇인가요?|배송은 며칠 걸리나요?|대표의 이름은 무엇인가요?")
]
LABELS = ("A", "A", "B", "C")
GOLD = ("A", "B", "AB", "C", "")
DOCS = {}
CASES = []
for lang, row in ROWS:
    fields = row.split("|")
    for i, passage in enumerate(fields[:4]):
        DOCS[f"bench-{lang}-{i}.txt"] = (passage, lang + LABELS[i])
    for question, labels in zip(fields[4:], GOLD, strict=True):
        CASES.append((lang, question, {lang + label for label in labels}))
for lang, questions in [
    ("zh", ["退货期限是多久？", "退货要出示什么？", "送货要多久？"]),
    ("ja", ["いつまで返品できますか？", "返品時の証明書は？", "届くまでの日数は？"]),
    ("ko", ["언제까지 반품할 수 있나요?", "반품 증빙은 무엇인가요?", "도착까지 얼마나 걸리나요?"]),
    ("zh", ["几天以内可以退货？"])
]:
    for question, label in zip(questions, "ABC"):
        CASES.append((lang, question, {"en" + label}))


def evaluate(search):
    import json
    from statistics import mean
    rows = []
    for index, (lang, question, gold) in enumerate(CASES):
        result = {"language": lang, "query": question, "gold": sorted(gold)}
        for mode in ("baseline", "mmr"):
            names = search(question, mode, index >= 20)
            hits = [DOCS[name][1] for name in names]
            result[mode] = dict(files=names,
                recall=len(gold.intersection(hits))/len(gold) if gold else None,
                duplicate=len(set(hits)) < len(hits),
                abstained=not hits)
        rows.append(result)
    summary = {}
    for mode in ("baseline", "mmr"):
        summary[mode] = {}
        for group in ("all", "en", "zh", "ja", "ko", "cross"):
            subset = rows[20:] if group == "cross" else [
                r for r in rows if group in ("all", r["language"])]
            answers = [r[mode] for r in subset if r["gold"]]
            unknown = [r[mode] for r in subset if not r["gold"]]
            summary[mode][group] = dict(n=len(subset),
                recall_at_2=mean(a["recall"] for a in answers),
                duplicate_pairs=sum(a["duplicate"] for a in answers),
                correct_abstentions=sum(a["abstained"] for a in unknown),
                unknown=len(unknown))
    return json.dumps(dict(summary=summary, details=rows), ensure_ascii=False, indent=2)


if __name__ == "__main__":
    import sys
    from pathlib import Path
    from types import SimpleNamespace
    from math import sqrt
    from .passage_diversity import diversify

    if len(sys.argv) == 2:
        folder = Path(sys.argv[1])
        folder.mkdir()
        for name, (body, _) in DOCS.items():
            (folder / name).write_text(body + ("\n" if name.endswith("-1.txt") else ""), encoding="utf8")
    else:
        def grams(text):
            text = text.casefold()
            return set(zip(text, text[1:]))

        vocab = sorted(set.union(*(grams(body) for body, _ in DOCS.values())))

        def search(question, mode, cross):
            query = grams(question)
            pool = []
            for name, (body, _) in DOCS.items():
                if cross and not name.startswith("bench-en-"):
                    continue
                terms = grams(body)
                score = len(query & terms) / sqrt(len(query)*len(terms))
                if score >= 0.15:
                    pool.append(SimpleNamespace(name=name, distance=1-score,
                        embedding=[int(g in terms) for g in vocab]))
            pool.sort(key=lambda c: c.distance)
            picks = diversify(pool[:8], 2, 0.15) if mode == "mmr" else pool[:2]
            return [c.name for c in picks]

        print(evaluate(search))
