from __future__ import annotations

import hashlib
import itertools
import math
from datetime import timedelta

from .config import EVENT_GAP_MINUTES, GPS_SPLIT_KM
from .models import Asset, Event


def _distance_km(a: Asset, b: Asset) -> float | None:
    if not all([a.lat, a.lon, b.lat, b.lon]):
        return None
    r = 6371.0
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dp = math.radians(b.lat - a.lat)
    dl = math.radians(b.lon - a.lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _event_id(assets: list[Asset]) -> str:
    first = assets[0]
    digest = hashlib.sha1(first.uuid.encode()).hexdigest()[:6]
    return f"evt-{first.date:%Y%m%d-%H%M}-{digest}"


def segment_events(
    assets: list[Asset],
    *,
    gap_minutes: int = EVENT_GAP_MINUTES,
    gps_km: float = GPS_SPLIT_KM,
) -> list[Event]:
    if not assets:
        return []
    ordered = sorted(assets, key=lambda a: a.date)
    gap = timedelta(minutes=gap_minutes)
    groups: list[list[Asset]] = [[ordered[0]]]
    for prev, cur in itertools.pairwise(ordered):
        split = (cur.date - prev.date) > gap
        if not split:
            d = _distance_km(prev, cur)
            split = d is not None and d > gps_km
        if split:
            groups.append([cur])
        else:
            groups[-1].append(cur)

    events = []
    for g in groups:
        if not g:
            continue
        events.append(Event(id=_event_id(g), start=g[0].date, end=g[-1].date, assets=g))
    return events
