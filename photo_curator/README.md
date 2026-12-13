# photo_curator — PhotoBuddy Tidy

Event-scoped photo/video dedup for a macOS Photos library. Point it at an
event ("yesterday", "2026-08-09", "last saturday"), and it:

1. proposes the event(s) in that window,
2. clusters near-duplicate shots,
3. scores each candidate (Apple's aesthetic scores + sharpness, exposure,
   local Vision face quality/eyes/smile),
4. selects up to N photos and M videos with a diversity bias,
5. writes an HTML review report + machine-readable plan,
6. applies the plan safely: a dated album by default, Recently Deleted only
   with explicit consent.

> Status: v0.2 — analysis is read-only; `apply` is explicit and reversible in
> album mode. No media leaves the Mac.

## Why

Consecutive shots of the same scene are usually not iOS "bursts" (burst metadata
is often absent), so time + visual similarity is required. A 40-asset event
often collapses to ~20 clusters, making the review a handful of decisions
instead of 40.

## Requirements

- macOS with a Photos library (tested on macOS 27 / M5)
- Python 3.11+
- `ffmpeg` for video poster frames (`brew install ffmpeg`)
- Optional: Swift toolchain for the PhotoKit bridge and Vision scorer

## Install

```bash
cd photo_curator
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Quick start

```bash
# Library totals
python -m photo_curator stats

# What happened yesterday?
python -m photo_curator events --text "yesterday"

# Analyze the first event in that window
python -m photo_curator analyze --text "yesterday" --event 0 --keep 3 --out report/

# Review report/index.html, edit choices if needed, then:
python -m photo_curator apply --plan report/plan.json            # dry run
python -m photo_curator apply --plan report/plan.json --yes      # move to a dated album
python -m photo_curator undo --manifest report/applied-*.json --yes

# Explicit range, 30-minute event gap
python -m photo_curator analyze --from 2026-08-09 --to 2026-08-10 --gap 30 --event 0
```

Open `report/index.html` in a browser. Uncheck a card (or click its image) to
trash it; keep it checked to keep it. **Export plan JSON** saves
`plan-edited.json`; pass that file to `apply`.

Supported `--text` windows: `today`, `yesterday`, `last night`, `last N days`,
`this week`, `last week`, `weekend`, `last saturday`, `2026-12-12`,
`2026-12-12 to 2026-12-13`. For anything else, pass `--from` / `--to`.

## How it works

| Stage | What it does |
|---|---|
| Scope | Reads `Photos.sqlite` read-only; excludes hidden assets, screenshots, and trashed items by default |
| Events | Splits on time gaps (default 20 min) and GPS jumps (> 1 km) |
| Render | Normalizes a 1024 px JPEG of the **current** version (edits applied) |
| Cluster | pHash + dHash + average-color similarity within a 10-min window (strong similarity merges outside it) |
| Score | Apple aesthetic/curation 0.24 + sharpness 0.28 + exposure 0.10 + contrast 0.06 + resolution 0.06 + face area 0.06 + baseline 0.05 + up to 0.15 face-quality bonus |
| Select | Greedy MMR across clusters: keep up to `--keep` photos and `--keep-videos` videos |
| Report | Static HTML + `plan.json`; no server, no CDN, no network |
| Apply | Re-checks safety flags, then moves to an album (default) or Recently Deleted (`--mode delete`) |

Protected by default (never proposed for trash): **favorites**, **edited**
assets, **hidden**, **screenshots**, and anything that could not be rendered.
`apply` re-checks these flags against the database and skips anything unsafe.

A protected asset still counts toward the quota, so "keep 3" means 3 total
keepers per event. If you have more favorites than the quota, all favorites are
kept and the rest are proposed for trash.

## Apply & undo

- **Album mode (default, safe).** `apply --yes` creates
  `PhotoBuddy Trash YYYY-MM-DD HHMMSS` and adds the rejected assets. Photos are
  **not deleted**. `undo --manifest ... --yes` deletes the album; the photos
  remain in the library.
- **Delete mode (explicit).** `apply --mode delete --yes` moves assets to
  **Recently Deleted** via PhotoKit. Requires Photos access for the terminal
  host; otherwise the command refuses. PhotoKit cannot restore them
  programmatically — use Photos → Recently Deleted within 30 days.

Every apply writes `applied-<timestamp>.json` next to the plan with the mode,
IDs, album, skip reasons, and counts. Keep it until you are sure.

## Vision scoring

`--vision auto` (default) runs a local Swift Vision/CoreImage scorer over the
rendered thumbnails: face count, face capture quality, eyes-open ratio, and
smile ratio. It adds up to 0.15 to the score. No image leaves the Mac. Use
`--vision off` to disable it.

Build it once:

```bash
cd swift/vision-score
mkdir -p .build
swiftc -O -swift-version 5 main.swift -o .build/vision-score \
  -framework Vision -framework CoreImage -framework ImageIO
```

Verify:

```bash
./.build/vision-score --path /path/to/image.jpg
```

## Rendering backends

`--renderer auto` tries, in order:

1. **PhotoKit bridge** (`swift/photokit-bridge`) — the only path that can also
   reach hidden assets later. Requires Photos access for the terminal host:
   *System Settings → Privacy & Security → Photos*.
2. **AppleScript export** — uses Photos' Automation permission; exports the
   current rendered JPEG (images) or MOV (videos, frame extracted with ffmpeg).
   This is the default fallback and needs no extra TCC grant beyond Automation.
3. **Photos derivatives** — the local 1024 px cache; fast but only covers a
   subset of recent photos.

Build the bridge:

```bash
cd swift/photokit-bridge
mkdir -p .build
swiftc -O -swift-version 5 main.swift -o .build/photokit-bridge \
  -framework Photos \
  -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker Info.plist
```

Then verify:

```bash
./.build/photokit-bridge count
./.build/photokit-bridge auth
```

For a stable permission identity, build the small app wrapper and run through it:

```bash
./build-app.sh
open -W -a "$PWD/PhotoBuddy Bridge.app" --args count   # JSON at /tmp/photokit-bridge.out
```

Bridge commands: `count`, `enumerate`, `render`, `render-batch`, `mutate`, `auth`, `debug`.
`render-batch --ids-file ids.txt --out-dir DIR --size 512` is the incremental
path used by the private Vault engine to pull hidden previews from iCloud.

If it prints `"status": "denied"`, grant Photos access to your terminal (or
VS Code) in System Settings, or keep using AppleScript. In `auto` mode the tool
falls back automatically. Delete mode always requires the bridge.

Exports are cached in `~/Library/Caches/photobuddy/thumbs/<uuid>.jpg`, keyed by
the asset's adjustment timestamp. Re-running an analyzed event takes < 1 s.

## Limitations (v0.2)

- Album mode is the safe default; delete mode is untested on this machine
  because Photos access is denied for the terminal host.
- Hidden assets are excluded by default (`--include-hidden` exists but is not
  the Vault flow).
- No MCP server yet; the CLI is the agent interface.
- Event segmentation is time/GPS only; it does not understand "orchestra
  performance" semantically.
- One event at a time; default cap 400 assets (`--max-assets`).
- AppleScript export of iCloud-only videos can take ~1 minute each; cached.
- `Photos.sqlite` is undocumented. The adapter checks the schema and fails with
  a clear message if macOS changes it. PhotoKit remains the source of truth.

## Privacy

- The database is opened read-only (`mode=ro`). No writes to `Photos.sqlite`.
- No network calls are made by this tool. Cloud LLM use is not implemented.
- `report/`, the cache, and manifests contain personal data. Keep them local;
  `report/` and the cache are git-ignored.
- The public repository contains code only — never a catalog, thumbnails,
  filenames, or plans.

## Layout

```text
photo_curator/
├── photo_curator/          # CLI, db, events, cluster, score, select, report, apply
├── swift/photokit-bridge/  # PhotoKit CLI (count/enumerate/render/mutate)
├── swift/vision-score/     # local Vision face/eye/smile scorer
├── tests/                  # synthetic fixtures only
└── requirements.txt
```

## Roadmap

- **v0.2 (done)** — safe apply/undo (album + Recently Deleted), local Vision
  face/eye/smile scoring.
- **v0.3** — video stability/audio scoring, MCP tools, calibration harness.
- **v0.4** — shared catalog + Vault (hidden media) engine; see the PhotoBuddy
  design book in the private Obsidian vault.
