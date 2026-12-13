from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Self

from .config import DEFAULT_LIBRARY
from .models import Asset

APPLE_EPOCH_OFFSET = 978_307_200  # 2001-01-01 UTC


class PhotosDBError(RuntimeError):
    pass


def resolve_library(library: str | Path | None = None) -> Path:
    path = Path(library).expanduser() if library else DEFAULT_LIBRARY
    if path.suffix != ".photoslibrary":
        # Allow passing either the package or its database directory.
        if (path / "database" / "Photos.sqlite").exists():
            pass
        elif path.name == "Photos.sqlite":
            path = path.parent.parent
        else:
            raise PhotosDBError(f"Not a Photos library: {path}")
    db = path / "database" / "Photos.sqlite"
    if not db.exists():
        raise PhotosDBError(f"Photos.sqlite not found under {path}")
    return path


class PhotosDB:
    """Read-only access to the Photos library database.

    This is an undocumented schema. It is used only as a fast metadata cache;
    every mutation goes through PhotoKit (see the Swift bridge).
    """

    def __init__(self, library: str | Path | None = None):
        self.library = resolve_library(library)
        self.db_path = self.library / "database" / "Photos.sqlite"
        uri = f"file:{self.db_path}?mode=ro"
        self.conn = sqlite3.connect(uri, uri=True)
        self.conn.row_factory = sqlite3.Row
        self._check_schema()

    def _check_schema(self) -> None:
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(ZASSET)")}
        required = {"ZUUID", "ZDATECREATED", "ZKIND", "ZHIDDEN", "ZTRASHEDSTATE"}
        missing = required - cols
        if missing:
            raise PhotosDBError(
                "Unsupported Photos schema (missing: " + ", ".join(sorted(missing)) + "). "
                "macOS may have changed Photos.sqlite; use the PhotoKit bridge instead."
            )

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @staticmethod
    def to_datetime(apple_seconds: float) -> datetime:
        return datetime.fromtimestamp(apple_seconds + APPLE_EPOCH_OFFSET)

    @staticmethod
    def to_apple(dt: datetime) -> float:
        return dt.timestamp() - APPLE_EPOCH_OFFSET

    def assets(
        self,
        start: datetime,
        end: datetime,
        *,
        include_hidden: bool = False,
        include_screenshots: bool = False,
    ) -> list[Asset]:
        sql = """
            SELECT Z_PK, ZUUID, ZFILENAME, ZDATECREATED, ZKIND, ZDURATION,
                   ZWIDTH, ZHEIGHT, ZLATITUDE, ZLONGITUDE, ZFAVORITE,
                   ZADJUSTMENTSSTATE, ZADJUSTMENTTIMESTAMP, ZISDETECTEDSCREENSHOT, ZHIDDEN,
                   ZCURATIONSCORE, ZOVERALLAESTHETICSCORE, ZICONICSCORE,
                   ZFACEAREAPOINTS
              FROM ZASSET
             WHERE ZTRASHEDSTATE = 0
               AND ZDATECREATED >= ? AND ZDATECREATED < ?
               AND (? OR ZHIDDEN = 0)
               AND (? OR ZISDETECTEDSCREENSHOT = 0)
             ORDER BY ZDATECREATED
        """
        rows = self.conn.execute(
            sql,
            (
                self.to_apple(start),
                self.to_apple(end),
                1 if include_hidden else 0,
                1 if include_screenshots else 0,
            ),
        ).fetchall()
        out: list[Asset] = []
        for r in rows:
            lat, lon = r["ZLATITUDE"], r["ZLONGITUDE"]
            if not lat or not lon:
                lat = lon = None
            out.append(
                Asset(
                    pk=r["Z_PK"],
                    uuid=r["ZUUID"],
                    filename=r["ZFILENAME"],
                    date=self.to_datetime(r["ZDATECREATED"]),
                    kind="video" if r["ZKIND"] == 1 else "photo",
                    duration=float(r["ZDURATION"] or 0.0),
                    width=int(r["ZWIDTH"] or 0),
                    height=int(r["ZHEIGHT"] or 0),
                    lat=lat,
                    lon=lon,
                    favorite=bool(r["ZFAVORITE"]),
                    edited=bool(r["ZADJUSTMENTSSTATE"]),
                    screenshot=bool(r["ZISDETECTEDSCREENSHOT"]),
                    hidden=bool(r["ZHIDDEN"]),
                    aesthetic=float(r["ZOVERALLAESTHETICSCORE"] or 0.0),
                    curation=float(r["ZCURATIONSCORE"] or 0.0),
                    iconic=float(r["ZICONICSCORE"] or 0.0),
                    face_area=float(r["ZFACEAREAPOINTS"] or 0.0),
                    adjustment_ts=float(r["ZADJUSTMENTTIMESTAMP"] or 0.0),
                )
            )
        return out


    def flags(self, uuids: list[str]) -> dict[str, dict]:
        """Return safety flags for the given asset UUIDs."""
        out: dict[str, dict] = {}
        for start in range(0, len(uuids), 400):
            chunk = uuids[start : start + 400]
            marks = ",".join("?" * len(chunk))
            rows = self.conn.execute(
                f"""SELECT ZUUID, ZFAVORITE, ZADJUSTMENTSSTATE, ZHIDDEN,
                           ZISDETECTEDSCREENSHOT, ZTRASHEDSTATE
                      FROM ZASSET WHERE ZUUID IN ({marks})""",
                chunk,
            ).fetchall()
            for r in rows:
                out[r["ZUUID"]] = {
                    "exists": True,
                    "favorite": bool(r["ZFAVORITE"]),
                    "edited": bool(r["ZADJUSTMENTSSTATE"]),
                    "hidden": bool(r["ZHIDDEN"]),
                    "screenshot": bool(r["ZISDETECTEDSCREENSHOT"]),
                    "trashed": bool(r["ZTRASHEDSTATE"]),
                }
        return out

    def stats(self) -> dict:
        def one(sql: str):
            return self.conn.execute(sql).fetchone()[0]

        total = one("SELECT COUNT(*) FROM ZASSET WHERE ZTRASHEDSTATE=0")
        hidden = one("SELECT COUNT(*) FROM ZASSET WHERE ZTRASHEDSTATE=0 AND ZHIDDEN=1")
        videos = one("SELECT COUNT(*) FROM ZASSET WHERE ZTRASHEDSTATE=0 AND ZKIND=1")
        screenshots = one("SELECT COUNT(*) FROM ZASSET WHERE ZTRASHEDSTATE=0 AND ZISDETECTEDSCREENSHOT=1")
        return {
            "library": str(self.library),
            "total": total,
            "hidden": hidden,
            "visible": total - hidden,
            "videos": videos,
            "screenshots": screenshots,
        }
