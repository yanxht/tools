from __future__ import annotations

from .cluster import asset_similarity
from .models import Asset, Cluster


def _best(c: Cluster, kind: str | None = None) -> Asset:
    pool = [a for a in c.assets if a.analyzed and a.decision != "protected"]
    if kind:
        pool = [a for a in pool if a.kind == kind]
    if not pool:
        pool = [a for a in c.assets if a.analyzed]
    return max(pool, key=lambda a: a.score)


def assign_decisions(
    assets: list[Asset],
    clusters: list[Cluster],
    *,
    keep_photos: int = 3,
    keep_videos: int = 2,
    diversity_lambda: float = 0.35,
) -> list[Cluster]:
    for a in assets:
        if not a.analyzed:
            a.decision, a.reason = "unanalyzed", "no local render available; kept untouched"
        elif a.favorite:
            a.decision, a.reason = "protected", "protected: favorite"
        elif a.edited:
            a.decision, a.reason = "protected", "protected: edited"
        else:
            a.decision, a.reason = "keep", ""

    for kind, quota in (("photo", keep_photos), ("video", keep_videos)):
        kclusters = [c for c in clusters if c.kind == kind]
        if not kclusters:
            continue
        protected = [a for a in assets if a.kind == kind and a.decision == "protected"]
        remaining = max(0, quota - len(protected))
        candidates = [
            c for c in kclusters if any(a.analyzed and a.decision != "protected" for a in c.assets)
        ]

        selected: list[Cluster] = []
        pool = list(candidates)
        while pool and len(selected) < remaining:
            best_cluster = None
            best_value = float("-inf")
            for c in pool:
                rep = _best(c, kind)
                sim = max((asset_similarity(rep, _best(s, kind)) for s in selected), default=0.0)
                value = rep.score - diversity_lambda * sim
                if value > best_value:
                    best_value, best_cluster = value, c
            if best_cluster is None:
                break
            selected.append(best_cluster)
            pool.remove(best_cluster)

        for c in selected:
            rep = _best(c, kind)
            rep.decision = "keep"
            rep.reason = f"best of {c.id} (score {rep.score:.2f})"
            for a in c.assets:
                if a is rep or a.decision in ("protected", "unanalyzed"):
                    continue
                a.decision = "trash"
                a.reason = f"duplicate in {c.id}; keeping {rep.uuid}"

        for c in kclusters:
            if c in selected:
                continue
            for a in c.assets:
                if a.decision in ("protected", "unanalyzed"):
                    continue
                a.decision = "trash"
                a.reason = f"not selected ({c.id}); event keeps up to {quota} {kind}s"

    return clusters


def summarize(assets: list[Asset]) -> dict:
    counts: dict[str, int] = {}
    for a in assets:
        counts[a.decision] = counts.get(a.decision, 0) + 1
    return {
        "total": len(assets),
        "keep": counts.get("keep", 0),
        "trash": counts.get("trash", 0),
        "protected": counts.get("protected", 0),
        "unanalyzed": counts.get("unanalyzed", 0),
    }
