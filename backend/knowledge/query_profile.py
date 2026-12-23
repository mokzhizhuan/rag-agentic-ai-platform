"""Deterministic query classification used to choose retrieval effort."""
import re

from .evidence_graph import decompose

_COMPARE = re.compile(r"\b(compare|versus|vs|difference|differ)\b|比较|对比|区别|比較|違い|비교|차이", re.I)
_BROAD = re.compile(r"\b(all|every|overview|summar\w+|entire|comprehensive)\b|所有|全部|概述|总结|すべて|概要|全体|모든|전체|요약", re.I)


def language(text):
    if re.search(r"[가-힣]", text):
        return "ko"
    if re.search(r"[ぁ-ヿ]", text):
        return "ja"
    return "zh" if re.search(r"[一-鿿]", text) else "en"


def profile(question):
    parts = decompose(question)
    if _COMPARE.search(question):
        kind = "compare"
    elif len(parts) > 1:
        kind = "multi"
    else:
        kind = "broad" if _BROAD.search(question) else "lookup"
    return dict(language=language(question), kind=kind, clauses=parts)
