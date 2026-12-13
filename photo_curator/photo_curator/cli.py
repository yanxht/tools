"""PhotoBuddy Tidy — event-scoped photo/video dedup.

Usage:
    python -m photo_curator events --text "yesterday"
    python -m photo_curator analyze --text "yesterday" --keep 3 --out report/
    python -m photo_curator analyze --from 2026-12-12 --to 2026-12-13 --event 0
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

from .apply import apply_plan, print_result, undo_manifest
from .cluster import add_signatures, cluster_assets
from .config import KEEP_PHOTOS, KEEP_VIDEOS, VERSION
from .db import PhotosDB, PhotosDBError
from .events import segment_events
from .render import Renderer
from .report import write_report
from .scope import parse_range
from .score import score_assets
from .select import assign_decisions, summarize
from .vision import score_images


def _date(s: str) -> datetime:
    try:
        return datetime.fromisoformat(s)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid date: {s}") from exc


def _add_scope(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--text", help='natural window, e.g. "yesterday", "last saturday", "last 3 days"')
    parser.add_argument("--from", dest="from_date", type=_date, help="start date/time (ISO)")
    parser.add_argument("--to", dest="to_date", type=_date, help="end date/time (ISO, exclusive)")
    parser.add_argument("--gap", type=int, default=None, help="event gap in minutes (default 20)")
    parser.add_argument("--include-hidden", action="store_true", help="include hidden assets (Vault territory; off by default)")
    parser.add_argument("--include-screenshots", action="store_true", help="include screenshots (off by default)")


def _scope(args) -> tuple[datetime, datetime]:
    if args.text:
        if args.from_date or args.to_date:
            raise ValueError("use either --text or --from/--to, not both")
        return parse_range(args.text)
    if not args.from_date:
        raise ValueError("provide --text or --from (and optionally --to)")
    start = args.from_date
    end = args.to_date or start + timedelta(days=1)
    if end <= start:
        raise ValueError("--to must be after --from")
    return start, end


def _events(args) -> int:
    start, end = _scope(args)
    with PhotosDB(args.library) as db:
        assets = db.assets(
            start, end,
            include_hidden=args.include_hidden,
            include_screenshots=args.include_screenshots,
        )
    gap = args.gap if args.gap is not None else 20
    events = segment_events(assets, gap_minutes=gap)
    events = events[: args.limit] if args.limit else events
    if args.json:
        print(json.dumps([e.summary() for e in events], indent=2))
        return 0
    if not events:
        print(f"No assets found between {start:%Y-%m-%d %H:%M} and {end:%Y-%m-%d %H:%M}.")
        return 0
    print(f"{len(events)} event(s) between {start:%Y-%m-%d %H:%M} and {end:%Y-%m-%d %H:%M}:")
    for i, e in enumerate(events):
        print(
            f"  [{i:2d}] {e.start:%Y-%m-%d %H:%M} → {e.end:%H:%M}  "
            f"{len(e.photos):3d} photos, {len(e.videos):2d} videos  ({e.id})"
        )
    print("\nAnalyze one with:  python -m photo_curator analyze --text \"…\" --event N")
    return 0


def _analyze(args) -> int:
    start, end = _scope(args)
    with PhotosDB(args.library) as db:
        assets = db.assets(
            start, end,
            include_hidden=args.include_hidden,
            include_screenshots=args.include_screenshots,
        )
    gap = args.gap if args.gap is not None else 20
    events = segment_events(assets, gap_minutes=gap)
    if not events:
        print("No assets in that window.", file=sys.stderr)
        return 1
    if args.event < 0 or args.event >= len(events):
        print(f"--event {args.event} out of range (found {len(events)})", file=sys.stderr)
        return 1
    event = events[args.event]
    if len(event.assets) > args.max_assets:
        print(
            f"Event has {len(event.assets)} assets (limit {args.max_assets}). "
            "Raise --max-assets or narrow the window.",
            file=sys.stderr,
        )
        return 1

    renderer = Renderer(
        db.library,
        cache_dir=Path(args.cache).expanduser() if args.cache else None,
        mode=args.renderer,
    )
    renderer.ensure(event.assets)

    for a in event.assets:
        add_signatures(a)
    vision_scores = {}
    if args.vision != "off":
        paths = [a.image_path for a in event.assets if a.image_path]
        vision_scores = score_images(paths)
    score_assets(event.assets, vision_scores)
    clusters = cluster_assets(event.assets)
    assign_decisions(
        event.assets,
        clusters,
        keep_photos=args.keep,
        keep_videos=args.keep_videos,
    )

    out_dir = Path(args.out).expanduser()
    write_report(
        event,
        clusters,
        out_dir,
        library=db.library,
        keep_photos=args.keep,
        keep_videos=args.keep_videos,
    )
    counts = summarize(event.assets)
    result = {
        "event": event.summary(),
        "counts": counts,
        "clusters": len(clusters),
        "report": str((out_dir / "index.html").resolve()),
        "plan": str((out_dir / "plan.json").resolve()),
    }
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Event {event.title} · {counts['total']} assets · {len(clusters)} cluster(s)")
        print(
            f"  keep {counts['keep']} · trash {counts['trash']} · "
            f"protected {counts['protected']} · unanalyzed {counts['unanalyzed']}"
        )
        print(f"  report: {result['report']}")
        print(f"  plan:   {result['plan']}")
        print("\nNothing was deleted. Review the report and export an edited plan.")
    return 0


def _apply(args) -> int:
    result = apply_plan(
        args.plan,
        mode=args.mode,
        name=args.name,
        yes=args.yes,
        library=args.library,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print_result(result)
    return 0


def _undo(args) -> int:
    result = undo_manifest(args.manifest, yes=args.yes)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result.get("dry_run"):
            print(f"Dry run: would delete album \"{result['album']}\" (photos are not deleted). Add --yes.")
        elif result.get("programmatic") is False:
            print(result["undo"])
        else:
            print(f"Removed album \"{result.get('album')}\". Photos remain in the library.")
            if result.get("manifest"):
                print(f"  manifest: {result['manifest']}")
    return 0


def _stats(args) -> int:
    with PhotosDB(args.library) as db:
        print(json.dumps(db.stats(), indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="photo_curator",
        description="PhotoBuddy Tidy: scope an event, cluster duplicates, propose keepers (read-only).",
    )
    p.add_argument("--library", default=None, help="path to .photoslibrary (default: ~/Pictures/Photos Library.photoslibrary)")
    p.add_argument("--version", action="version", version=f"photo_curator {VERSION}")
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("events", help="list candidate events in a window")
    _add_scope(e)
    e.add_argument("--limit", type=int, default=20)
    e.add_argument("--json", action="store_true")
    e.set_defaults(func=_events)

    a = sub.add_parser("analyze", help="analyze one event and write an HTML report")
    _add_scope(a)
    a.add_argument("--event", type=int, default=0, help="event index from `events` (default 0)")
    a.add_argument("--keep", type=int, default=KEEP_PHOTOS, help=f"photos to keep per event (default {KEEP_PHOTOS})")
    a.add_argument("--keep-videos", type=int, default=KEEP_VIDEOS, help=f"videos to keep per event (default {KEEP_VIDEOS})")
    a.add_argument("--out", default="report", help="output directory (default ./report)")
    a.add_argument("--cache", default=None, help="thumbnail cache directory")
    a.add_argument("--renderer", choices=["auto", "bridge", "applescript", "derivatives", "none"], default="auto")
    a.add_argument("--vision", choices=["auto", "off"], default="auto", help="local Vision face/eye/smile scoring")
    a.add_argument("--max-assets", type=int, default=400)
    a.add_argument("--json", action="store_true")
    a.set_defaults(func=_analyze)

    ap = sub.add_parser("apply", help="apply a plan (album by default)")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--mode", choices=["album", "delete"], default="album")
    ap.add_argument("--name", default=None, help="album name (album mode)")
    ap.add_argument("--yes", action="store_true", help="actually perform the action")
    ap.add_argument("--json", action="store_true")
    ap.set_defaults(func=_apply)

    un = sub.add_parser("undo", help="undo an album-mode apply")
    un.add_argument("--manifest", required=True)
    un.add_argument("--yes", action="store_true")
    un.add_argument("--json", action="store_true")
    un.set_defaults(func=_undo)

    s = sub.add_parser("stats", help="library totals")
    s.set_defaults(func=_stats)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (PhotosDBError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
