from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageOps

from .config import DEFAULT_CACHE, EXPORT_TIMEOUT_SECONDS, THUMB_SIZE
from .models import Asset

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif"}
VIDEO_SUFFIXES = {".mov", ".mp4", ".m4v", ".avi"}
_APPLESCRIPT_CHUNK = 60


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _applescript_quote(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def find_bridge() -> Path | None:
    env = os.environ.get("PHOTOKIT_BRIDGE")
    root = Path(__file__).resolve().parent.parent
    candidates = [
        Path(env) if env else None,
        root / "swift" / "photokit-bridge" / ".build" / "photokit-bridge",
        Path.home() / ".local" / "bin" / "photokit-bridge",
    ]
    for c in candidates:
        if c and c.exists() and os.access(c, os.X_OK):
            return c
    return None


def bridge_status(bridge: Path | None) -> str | None:
    if not bridge:
        return None
    try:
        out = subprocess.run(
            [str(bridge), "auth"], check=False, capture_output=True, text=True, timeout=45
        )
        data = json.loads(out.stdout or "{}")
        return data.get("status")
    except Exception:  # noqa: BLE001
        return None


class Renderer:
    """Produce a normalized 1024px JPEG for each asset.

    Order: PhotoKit bridge (best) → AppleScript export (no extra permission
    beyond Automation) → Photos' local derivatives (fast, partial).
    """

    def __init__(
        self,
        library: Path,
        cache_dir: Path | None = None,
        *,
        mode: str = "auto",
        thumb_size: int = THUMB_SIZE,
        workers: int = 4,
    ):
        self.library = library
        self.cache = Path(cache_dir).expanduser() if cache_dir else DEFAULT_CACHE
        self.thumbs = self.cache / "thumbs"
        self.raw = self.cache / "raw"
        self.thumbs.mkdir(parents=True, exist_ok=True)
        self.raw.mkdir(parents=True, exist_ok=True)
        self.mode = mode
        self.thumb_size = thumb_size
        self.workers = max(1, workers)
        self.bridge = self._find_bridge()
        self._bridge_ok: bool | None = None
        self.ffmpeg = shutil.which("ffmpeg")

    # ---------- public ----------

    def ensure(self, assets: list[Asset]) -> None:
        pending = [a for a in assets if not self._cache_valid(a)]
        if not pending:
            for a in assets:
                a.image_path = self.thumbs / f"{a.uuid}.jpg"
                a.analyzed = True
            return

        _log(f"Rendering {len(pending)} of {len(assets)} assets (mode={self.mode})…")
        if self.mode in ("auto", "bridge") and self._bridge_available():
            self._render_bridge(pending)
        pending = [a for a in pending if not self._cache_valid(a)]
        if pending and self.mode in ("auto", "applescript"):
            self._render_applescript(pending)
        pending = [a for a in pending if not self._cache_valid(a)]
        if pending and self.mode in ("auto", "derivatives"):
            self._render_derivatives(pending)
        pending = [a for a in pending if not self._cache_valid(a)]
        if pending:
            _log(f"{len(pending)} asset(s) could not be rendered; they will be kept untouched.")

        for a in assets:
            path = self.thumbs / f"{a.uuid}.jpg"
            if path.exists():
                a.image_path = path
                a.analyzed = True

    # ---------- cache ----------

    def _cache_valid(self, asset: Asset) -> bool:
        img = self.thumbs / f"{asset.uuid}.jpg"
        if not img.exists() or img.stat().st_size == 0:
            return False
        meta = self.thumbs / f"{asset.uuid}.json"
        if meta.exists():
            try:
                return json.loads(meta.read_text()).get("adjustment_ts") == asset.adjustment_ts
            except Exception:  # noqa: BLE001
                return False
        return True

    def _mark(self, asset: Asset) -> None:
        (self.thumbs / f"{asset.uuid}.json").write_text(
            json.dumps({"adjustment_ts": asset.adjustment_ts, "size": self.thumb_size})
        )

    # ---------- bridge ----------

    def _find_bridge(self) -> Path | None:
        return find_bridge()

    def _bridge_available(self) -> bool:
        if self._bridge_ok is not None:
            return self._bridge_ok
        if not self.bridge:
            self._bridge_ok = False
            return False
        try:
            out = subprocess.run(
                [str(self.bridge), "auth"], check=False, capture_output=True, text=True, timeout=45
            )
            data = json.loads(out.stdout or "{}")
            self._bridge_ok = data.get("status") in ("authorized", "limited")
            if not self._bridge_ok:
                _log(
                    "PhotoKit access is not granted to this terminal. "
                    "Grant it in System Settings → Privacy & Security → Photos, "
                    "or keep using the AppleScript renderer."
                )
        except Exception as exc:  # noqa: BLE001  # pragma: no cover - environment dependent
            _log(f"PhotoKit bridge unavailable: {exc}")
            self._bridge_ok = False
        return self._bridge_ok

    def _render_bridge(self, assets: list[Asset]) -> None:
        def one(asset: Asset) -> None:
            tmp = self.raw / f"{asset.uuid}.jpg"
            try:
                subprocess.run(
                    [str(self.bridge), "render", "--id", asset.local_id, "--out", str(tmp), "--size", str(self.thumb_size)],
                    capture_output=True,
                    text=True,
                    timeout=300,
                    check=True,
                )
                self._finalize(asset, tmp)
            except Exception:  # noqa: BLE001
                return

        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            list(pool.map(one, assets))
        _log(f"PhotoKit rendered {sum(1 for a in assets if self._cache_valid(a))}/{len(assets)}")

    # ---------- applescript ----------

    def _render_applescript(self, assets: list[Asset]) -> None:
        for start in range(0, len(assets), _APPLESCRIPT_CHUNK):
            chunk = assets[start : start + _APPLESCRIPT_CHUNK]
            for asset in chunk:
                (self.raw / asset.uuid).mkdir(parents=True, exist_ok=True)
            lines = ['tell application "Photos"']
            for asset in chunk:
                dest = self.raw / asset.uuid
                lines.append("  try")
                lines.append(
                    f'    export {{media item id "{asset.local_id}"}} to POSIX file "{_applescript_quote(str(dest))}"'
                )
                lines.append("  end try")
            lines.append("end tell")
            script = "\n".join(lines)
            try:
                subprocess.run(
                    ["osascript", "-"], check=False, input=script, text=True,
                    capture_output=True, timeout=EXPORT_TIMEOUT_SECONDS,
                )
            except subprocess.TimeoutExpired:
                _log("AppleScript export timed out; continuing with what was written.")
            for asset in chunk:
                src = self._pick_exported(self.raw / asset.uuid)
                if not src:
                    continue
                if src.suffix.lower() in VIDEO_SUFFIXES:
                    frame = self._video_frame(asset, src)
                    if frame:
                        self._finalize(asset, frame)
                    else:
                        _log(f"Could not extract a frame from {src.name}")
                else:
                    self._finalize(asset, src)
            done = sum(1 for a in chunk if self._cache_valid(a))
            _log(f"AppleScript exported {done}/{len(chunk)} (total {min(start + len(chunk), len(assets))}/{len(assets)})")

    def _pick_exported(self, folder: Path) -> Path | None:
        if not folder.exists():
            return None
        files = [p for p in folder.iterdir() if p.is_file()]
        if not files:
            return None
        return max(files, key=lambda p: p.stat().st_size)

    def _video_frame(self, asset: Asset, src: Path) -> Path | None:
        if not self.ffmpeg:
            return None
        out = self.raw / f"{asset.uuid}.frame.jpg"
        seconds = min(1.0, max(0.0, (asset.duration or 2.0) / 3.0))
        cmd = [
            self.ffmpeg, "-loglevel", "error", "-y",
            "-ss", f"{seconds:.2f}", "-i", str(src),
            "-frames:v", "1", "-vf", f"scale='min({self.thumb_size},iw)':-2",
            str(out),
        ]
        try:
            subprocess.run(cmd, capture_output=True, timeout=90, check=True)
            return out if out.exists() else None
        except Exception:  # noqa: BLE001
            return None

    # ---------- derivatives ----------

    def _render_derivatives(self, assets: list[Asset]) -> None:
        root = self.library / "resources" / "derivatives"
        found = 0
        for asset in assets:
            hits = [
                p for p in root.glob(f"{asset.uuid[0].upper()}/{asset.uuid}*")
                if p.suffix.lower() in IMAGE_SUFFIXES
            ]
            if not hits:
                continue
            src = max(hits, key=lambda p: p.stat().st_size)
            try:
                self._finalize(asset, src)
                found += 1
            except Exception:  # noqa: BLE001, S112
                continue
        if found:
            _log(f"Derivatives supplied {found}/{len(assets)}")

    # ---------- normalize ----------

    def _finalize(self, asset: Asset, src: Path) -> None:
        dst = self.thumbs / f"{asset.uuid}.jpg"
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im)
            im = im.convert("RGB")
            im.thumbnail((self.thumb_size, self.thumb_size), Image.LANCZOS)
            im.save(dst, "JPEG", quality=86, optimize=True)
        self._mark(asset)
