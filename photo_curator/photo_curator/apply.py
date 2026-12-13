"""Apply a Tidy plan safely.

Default mode moves rejected assets into a dated Photos album (reversible by
deleting the album). `--mode delete` moves them to Recently Deleted via
PhotoKit and requires explicit consent plus Photos access.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from .db import PhotosDB
from .render import bridge_status, find_bridge


def _q(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _osa(script: str, timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["osascript", "-"], check=False, input=script, text=True,
        capture_output=True, timeout=timeout,
    )


def _load_plan(path: Path) -> dict:
    data = json.loads(path.read_text())
    if "decisions" not in data:
        raise ValueError(f"{path} is not a photo_curator plan")
    return data


def _eligible(plan: dict, library: str | Path | None) -> tuple[list[str], list[dict]]:
    trashed = [d for d in plan["decisions"] if d.get("decision") == "trash"]
    uuids = [d["uuid"] for d in trashed]
    lib = library or plan.get("library")
    if not lib:
        raise ValueError("plan has no library path; pass --library")
    with PhotosDB(lib) as db:
        flags = db.flags(uuids)
    ok: list[str] = []
    skipped: list[dict] = []
    for uuid in uuids:
        f = flags.get(uuid)
        if not f or not f["exists"]:
            skipped.append({"uuid": uuid, "reason": "not found in library"})
        elif f["trashed"]:
            skipped.append({"uuid": uuid, "reason": "already trashed"})
        elif f["favorite"]:
            skipped.append({"uuid": uuid, "reason": "favorite (protected)"})
        elif f["edited"]:
            skipped.append({"uuid": uuid, "reason": "edited (protected)"})
        elif f["hidden"]:
            skipped.append({"uuid": uuid, "reason": "hidden (Vault territory)"})
        elif f["screenshot"]:
            skipped.append({"uuid": uuid, "reason": "screenshot (protected)"})
        else:
            ok.append(uuid)
    return ok, skipped


def _album_apply(name: str, uuids: list[str]) -> tuple[int, str]:
    ids = ", ".join(f'"{_q(u)}/L0/001"' for u in uuids)
    script = f'''tell application "Photos"
  set theAlbum to make new album named "{_q(name)}"
  repeat with theID in {{{ids}}}
    try
      add {{media item id (contents of theID)}} to theAlbum
    on error errMsg
    end try
  end repeat
end tell
'''
    proc = _osa(script)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip() or "AppleScript failed")
    count = _osa(f'tell application "Photos" to count of media items of album "{_q(name)}"', timeout=120)
    try:
        applied = int((count.stdout or "0").strip())
    except ValueError:
        applied = 0
    return applied, "applescript"


def _bridge_apply(bridge: Path, action: str, uuids: list[str], name: str | None) -> tuple[int, str]:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
        fh.write("\n".join(uuids))
        ids_file = fh.name
    cmd = [str(bridge), "mutate", "--action", action, "--ids-file", ids_file]
    if name:
        cmd += ["--name", name]
    proc = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=900)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip() or "PhotoKit mutation failed")
    try:
        data = json.loads(proc.stdout)
        return int(data.get("applied", len(uuids))), "photokit"
    except Exception:  # noqa: BLE001
        return len(uuids), "photokit"


def apply_plan(
    plan_path: str | Path,
    *,
    mode: str = "album",
    name: str | None = None,
    yes: bool = False,
    library: str | Path | None = None,
) -> dict:
    path = Path(plan_path).expanduser().resolve()
    plan = _load_plan(path)
    uuids, skipped = _eligible(plan, library)
    stamp = datetime.now().strftime("%Y-%m-%d %H%M%S")
    album = name or f"PhotoBuddy Trash {stamp}"

    result = {
        "plan": str(path),
        "mode": mode,
        "requested": len([d for d in plan["decisions"] if d.get("decision") == "trash"]),
        "eligible": len(uuids),
        "skipped": skipped,
        "album": album if mode == "album" else None,
        "method": None,
        "applied": 0,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    if not uuids:
        return result
    if not yes:
        result["dry_run"] = True
        return result

    if mode == "album":
        try:
            applied, method = _album_apply(album, uuids)
        except Exception as exc:
            raise RuntimeError(f"album apply failed: {exc}") from exc
        result["applied"], result["method"] = applied, method
        if applied < len(uuids):
            result["warning"] = f"album contains {applied} of {len(uuids)} requested assets"
    elif mode == "delete":
        bridge = find_bridge()
        if bridge_status(bridge) not in ("authorized", "limited"):
            raise RuntimeError(
                "delete mode needs PhotoKit access. Grant Photos access to this terminal "
                "in System Settings → Privacy & Security → Photos, or use --mode album."
            )
        applied, method = _bridge_apply(bridge, "delete", uuids, None)  # type: ignore[arg-type]
        result["applied"], result["method"] = applied, method
        result["undo"] = "Photos → Recently Deleted (30 days); PhotoKit cannot restore programmatically"
    else:
        raise ValueError(f"unknown mode: {mode}")

    manifest = path.parent / f"applied-{datetime.now():%Y%m%d-%H%M%S}.json"
    manifest.write_text(json.dumps({**result, "ids": uuids}, indent=2))
    result["manifest"] = str(manifest)
    return result


def undo_manifest(manifest_path: str | Path, *, yes: bool = False) -> dict:
    path = Path(manifest_path).expanduser().resolve()
    data = json.loads(path.read_text())
    if data.get("mode") != "album":
        return {
            "mode": data.get("mode"),
            "undo": "Restore the items from Photos → Recently Deleted within 30 days.",
            "programmatic": False,
        }
    album = data.get("album")
    if not album:
        raise ValueError("manifest has no album name")
    if not yes:
        return {"dry_run": True, "album": album, "action": "delete album (photos are not deleted)"}
    proc = _osa(f'tell application "Photos" to delete album "{_q(album)}"', timeout=180)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip() or "could not delete album")
    out = path.parent / f"undone-{datetime.now():%Y%m%d-%H%M%S}.json"
    result = {"ok": True, "album": album, "undone_at": datetime.now().isoformat(timespec="seconds")}
    out.write_text(json.dumps(result, indent=2))
    result["manifest"] = str(out)
    return result


def print_result(result: dict) -> None:
    if result.get("error"):
        print(f"error: {result['error']}", file=sys.stderr)
        return
    if result.get("dry_run"):
        if result.get("mode") == "album" or not result.get("mode"):
            print(
                f"Dry run: would move {result['eligible']} asset(s) to album "
                f"\"{result.get('album')}\". Add --yes to apply."
            )
        else:
            print(f"Dry run: would apply mode={result['mode']} to {result['eligible']} asset(s). Add --yes to apply.")
    else:
        print(
            f"Applied {result.get('applied', 0)} asset(s) via {result.get('method')}"
            + (f" to album \"{result['album']}\"" if result.get("album") else "")
        )
        if result.get("manifest"):
            print(f"  manifest: {result['manifest']}")
        if result.get("warning"):
            print(f"  warning: {result['warning']}")
        if result.get("undo"):
            print(f"  undo: {result['undo']}")
        elif result.get("album"):
            print(f"  undo: python -m photo_curator undo --manifest {result['manifest']} --yes")
    if result.get("skipped"):
        print(f"  skipped {len(result['skipped'])} protected/missing asset(s):")
        for s in result["skipped"][:10]:
            print(f"    - {s['uuid']}: {s['reason']}")
