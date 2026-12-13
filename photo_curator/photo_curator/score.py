from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .models import Asset


def _percentile_rank(values: list[float]) -> list[float]:
    """Map raw values to robust 0..1 ranks; ties share their average rank."""
    if not values:
        return []
    if max(values) - min(values) < 1e-9:
        return [0.0] * len(values)
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    denom = max(1, len(values) - 1)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = ((i + j) / 2.0) / denom
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def _sharpness(img: Image.Image) -> float:
    gray = img.convert("L").resize((min(512, img.width), min(512, img.height)), Image.LANCZOS)
    a = np.asarray(gray, dtype=np.float32)
    lap = (
        -4.0 * a
        + np.roll(a, 1, axis=0)
        + np.roll(a, -1, axis=0)
        + np.roll(a, 1, axis=1)
        + np.roll(a, -1, axis=1)
    )
    return float(lap.var())


def _exposure(img: Image.Image) -> tuple[float, float]:
    a = np.asarray(img.convert("L"), dtype=np.uint8)
    clipped = float(((a <= 5) | (a >= 250)).mean())
    exposure = max(0.0, 1.0 - clipped * 3.0)
    contrast = min(1.0, float(a.std()) / 64.0)
    return exposure, contrast


def score_assets(assets: list[Asset], vision_scores: dict[str, dict] | None = None) -> None:
    """Fill asset.score / asset.breakdown for every analyzed asset."""
    analyzed = [a for a in assets if a.analyzed and a.image_path]
    if not analyzed:
        return
    vision_scores = vision_scores or {}
    for asset in analyzed:
        v = vision_scores.get(str(Path(asset.image_path).resolve())) if asset.image_path else None
        if v:
            asset.face_count = int(v.get("faces", 0))
            asset.face_quality = float(v.get("face_quality", 0.0))
            asset.smile = float(v.get("smile", 0.0))
            asset.eyes_open = float(v.get("eyes_open", 0.0))

    raw_sharp: list[float] = []
    raw_exposure: list[float] = []
    raw_contrast: list[float] = []
    raw_face: list[float] = []
    for asset in analyzed:
        try:
            with Image.open(asset.image_path) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((512, 512), Image.LANCZOS)
                raw_sharp.append(_sharpness(im))
                ex, ct = _exposure(im)
                raw_exposure.append(ex)
                raw_contrast.append(ct)
        except Exception:  # noqa: BLE001
            raw_sharp.append(0.0)
            raw_exposure.append(0.0)
            raw_contrast.append(0.0)
        raw_face.append(asset.face_area)

    sharp = _percentile_rank(raw_sharp)
    face = _percentile_rank(raw_face)
    contrast = _percentile_rank(raw_contrast)

    for i, asset in enumerate(analyzed):
        apple = 0.5 * asset.aesthetic + 0.3 * max(0.0, min(1.0, asset.curation)) + 0.2 * ((asset.iconic + 1.0) / 2.0)
        resolution = min(1.0, asset.megapixels / 12.0)
        breakdown = {
            "apple": round(max(0.0, min(1.0, apple)), 4),
            "sharpness": round(sharp[i], 4),
            "exposure": round(raw_exposure[i], 4),
            "contrast": round(contrast[i], 4),
            "resolution": round(resolution, 4),
            "face": round(face[i], 4),
        }
        face_bonus = 0.0
        if asset.face_count > 0:
            quality = 0.6 * asset.face_quality + 0.2 * asset.eyes_open + 0.2 * asset.smile
            face_bonus = 0.15 * max(0.0, min(1.0, quality))
            breakdown["face_quality"] = round(asset.face_quality, 4)
            breakdown["eyes_open"] = round(asset.eyes_open, 4)
            breakdown["smile"] = round(asset.smile, 4)
        score = (
            0.24 * breakdown["apple"]
            + 0.28 * breakdown["sharpness"]
            + 0.10 * breakdown["exposure"]
            + 0.06 * breakdown["contrast"]
            + 0.06 * breakdown["resolution"]
            + 0.06 * breakdown["face"]
            + face_bonus
            + 0.05  # baseline so a flat image is not zeroed
        )
        if asset.kind == "video":
            # Prefer higher-resolution clips slightly; stability/audio lands next.
            score += 0.03 * min(1.0, resolution)
        asset.score = round(min(1.0, score), 4)
        asset.breakdown = breakdown
