from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path


def find_vision() -> Path | None:
    env = os.environ.get("PHOTOBUDDY_VISION")
    root = Path(__file__).resolve().parent.parent
    candidates = [
        Path(env) if env else None,
        root / "swift" / "vision-score" / ".build" / "vision-score",
        Path.home() / ".local" / "bin" / "vision-score",
    ]
    for c in candidates:
        if c and c.exists() and os.access(c, os.X_OK):
            return c
    return None


def score_images(paths: list[Path], binary: Path | None = None) -> dict[str, dict]:
    """Run the local Vision scorer once over a batch of images."""
    binary = binary or find_vision()
    if not binary or not paths:
        return {}
    resolved = [str(Path(p).resolve()) for p in paths]
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
        fh.write("\n".join(resolved))
        manifest = fh.name
    try:
        proc = subprocess.run(
            [str(binary), "--manifest", manifest],
            check=False,
            capture_output=True,
            text=True,
            timeout=1800,
        )
        if proc.returncode != 0:
            return {}
        rows = json.loads(proc.stdout)
    except Exception:  # noqa: BLE001
        return {}
    return {r["path"]: r for r in rows if "path" in r and "error" not in r}
