from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class Asset:
    pk: int
    uuid: str
    filename: str | None
    date: datetime
    kind: str  # "photo" | "video"
    duration: float
    width: int
    height: int
    lat: float | None
    lon: float | None
    favorite: bool
    edited: bool
    screenshot: bool
    hidden: bool
    aesthetic: float
    curation: float
    iconic: float
    face_area: float
    adjustment_ts: float = 0.0

    image_path: Path | None = None
    phash: int | None = None
    dhash: int | None = None
    color: tuple[float, float, float] | None = None
    analyzed: bool = False
    face_count: int = 0
    face_quality: float = 0.0
    smile: float = 0.0
    eyes_open: float = 0.0

    score: float = 0.0
    breakdown: dict[str, float] = field(default_factory=dict)
    decision: str = "keep"  # keep | trash | protected | unanalyzed
    reason: str = ""

    @property
    def local_id(self) -> str:
        return f"{self.uuid}/L0/001"

    @property
    def megapixels(self) -> float:
        return (self.width * self.height) / 1_000_000.0

    @property
    def label(self) -> str:
        return self.filename or self.uuid


@dataclass
class Event:
    id: str
    start: datetime
    end: datetime
    assets: list[Asset]

    @property
    def photos(self) -> list[Asset]:
        return [a for a in self.assets if a.kind == "photo"]

    @property
    def videos(self) -> list[Asset]:
        return [a for a in self.assets if a.kind == "video"]

    @property
    def title(self) -> str:
        return self.start.strftime("%Y-%m-%d %H:%M")

    def summary(self) -> dict:
        return {
            "id": self.id,
            "start": self.start.isoformat(timespec="minutes"),
            "end": self.end.isoformat(timespec="minutes"),
            "title": self.title,
            "photos": len(self.photos),
            "videos": len(self.videos),
            "total": len(self.assets),
            "sample_uuids": [a.uuid for a in self.assets[:4]],
        }


@dataclass
class Cluster:
    id: str
    kind: str
    assets: list[Asset]
    similarity: float = 1.0

    @property
    def start(self) -> datetime:
        return min(a.date for a in self.assets)

    @property
    def best(self) -> Asset:
        return max(self.assets, key=lambda a: a.score)

    @property
    def representative(self) -> Asset:
        return self.best

    def summary(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "start": self.start.isoformat(timespec="seconds"),
            "count": len(self.assets),
            "uuids": [a.uuid for a in self.assets],
            "best_uuid": self.best.uuid,
            "best_score": round(self.best.score, 4),
        }
