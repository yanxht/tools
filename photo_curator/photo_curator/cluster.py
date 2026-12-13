from __future__ import annotations

import math
from datetime import timedelta

from PIL import Image, ImageStat

from .config import (
    CLUSTER_SIMILARITY,
    CLUSTER_STRONG_SIMILARITY,
    CLUSTER_TIME_WINDOW_MINUTES,
)
from .models import Asset, Cluster


def _bits(value: int) -> int:
    return value.bit_count()


def _phash(img: Image.Image, size: int = 16) -> int:
    # A compact DCT-free implementation: average hash over 16x16 provides a
    # stable baseline without pulling in scipy. imagehash is used when present.
    try:
        import imagehash

        return int(str(imagehash.phash(img, hash_size=size)), 16)
    except Exception:  # noqa: BLE001, S110
        pass
    small = img.convert("L").resize((size, size), Image.LANCZOS)
    pixels = list(small.getdata())
    mean = sum(pixels) / len(pixels)
    bits = 0
    for p in pixels:
        bits = (bits << 1) | (1 if p >= mean else 0)
    return bits


def _dhash(img: Image.Image, size: int = 16) -> int:
    try:
        import imagehash

        return int(str(imagehash.dhash(img, hash_size=size)), 16)
    except Exception:  # noqa: BLE001, S110
        pass
    small = img.convert("L").resize((size + 1, size), Image.LANCZOS)
    pixels = list(small.getdata())
    bits = 0
    for row in range(size):
        for col in range(size):
            left = pixels[row * (size + 1) + col]
            right = pixels[row * (size + 1) + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return bits


def _average_color(img: Image.Image) -> tuple[float, float, float]:
    stat = ImageStat.Stat(img.convert("RGB").resize((8, 8)))
    return tuple(stat.mean)  # type: ignore[return-value]


def add_signatures(asset: Asset) -> None:
    if not asset.image_path or asset.phash is not None:
        return
    with Image.open(asset.image_path) as im:
        im = im.convert("RGB")
        im.thumbnail((512, 512), Image.LANCZOS)
        asset.phash = _phash(im)
        asset.dhash = _dhash(im)
        asset.color = _average_color(im)


def asset_similarity(a: Asset, b: Asset) -> float:
    if a.phash is None or b.phash is None or a.dhash is None or b.dhash is None:
        return 0.0
    ph = 1.0 - _bits(a.phash ^ b.phash) / 256.0
    dh = 1.0 - _bits(a.dhash ^ b.dhash) / 256.0
    if a.color and b.color:
        dist = math.dist(a.color, b.color) / (255 * math.sqrt(3))
        col = 1.0 - dist
    else:
        col = 0.5
    sim = 0.60 * ph + 0.25 * dh + 0.15 * col
    if a.height and b.height and a.width and b.width:
        ra, rb = a.width / a.height, b.width / b.height
        if max(ra, rb) / max(1e-6, min(ra, rb)) > 1.35:
            sim *= 0.85
    return max(0.0, min(1.0, sim))


class _UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def cluster_assets(
    assets: list[Asset],
    *,
    time_window_minutes: int = CLUSTER_TIME_WINDOW_MINUTES,
) -> list[Cluster]:
    analyzed = [a for a in assets if a.analyzed and a.phash is not None]
    if not analyzed:
        return []

    uf = _UnionFind(len(analyzed))
    window = timedelta(minutes=time_window_minutes)
    for i, a in enumerate(analyzed):
        for j in range(i + 1, len(analyzed)):
            b = analyzed[j]
            if a.kind != b.kind:
                continue
            if b.date - a.date > timedelta(hours=6):
                break
            sim = asset_similarity(a, b)
            within = (b.date - a.date) <= window
            if (within and sim >= CLUSTER_SIMILARITY) or sim >= CLUSTER_STRONG_SIMILARITY:
                uf.union(i, j)

    groups: dict[int, list[Asset]] = {}
    for idx, asset in enumerate(analyzed):
        groups.setdefault(uf.find(idx), []).append(asset)

    clusters: list[Cluster] = []
    ordered = sorted(groups.values(), key=lambda g: min(a.date for a in g))
    counters = {"photo": 0, "video": 0}
    for group in ordered:
        kind = group[0].kind
        counters[kind] += 1
        best = max(group, key=lambda a: a.score)
        sims = [asset_similarity(best, x) for x in group if x is not best]
        clusters.append(
            Cluster(
                id=f"c{counters[kind]:02d}-{kind}",
                kind=kind,
                assets=sorted(group, key=lambda a: a.date),
                similarity=sum(sims) / len(sims) if sims else 1.0,
            )
        )
    return clusters
