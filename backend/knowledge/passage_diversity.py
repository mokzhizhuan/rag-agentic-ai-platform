"""Optional MMR for a bounded, already authorized cosine-ranked pool."""
from math import isfinite, sqrt


def diversify(chunks, limit, threshold, relevance_weight=0.7):
    if not 0 < relevance_weight <= 1:
        raise ValueError("Invalid relevance weight")
    remaining = []
    for chunk in chunks:
        if chunk.distance is None:
            continue
        relevance = 1 - float(chunk.distance)
        if not isfinite(relevance) or relevance < threshold:
            continue
        vector = tuple(map(float, chunk.embedding))
        norm = sqrt(sum(x*x for x in vector))
        if norm and isfinite(norm):
            remaining.append((chunk, relevance, tuple(x/norm for x in vector), 0.0))

    selected = []
    while remaining and len(selected) < limit:
        # Stable ties preserve the original distance, primary-key ordering.
        best = max(range(len(remaining)), key=lambda i:
                   relevance_weight * remaining[i][1]
                   - (1 - relevance_weight) * remaining[i][3])
        pick, _, direction, _ = remaining.pop(best)
        selected.append(pick)
        if len(selected) == limit or relevance_weight == 1:
            continue
        for i, (chunk, score, vector, penalty) in enumerate(remaining):
            similarity = sum(x*y for x, y in zip(direction, vector, strict=True))
            remaining[i] = chunk, score, vector, max(penalty, similarity)
    return selected
