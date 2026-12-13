# photo_curator — PhotoBuddy Tidy

Event-scoped photo/video dedup for a macOS Photos library. Point it at an
event ("yesterday", "2026-08-09", "last saturday"), and it:

1. proposes the event(s) in that window,
2. clusters near-duplicate shots,
3. scores each candidate (Apple's aesthetic scores + sharpness, exposure, faces),
4. selects up to N photos and M videos with a diversity bias,
5. writes a **read-only** HTML review report + machine-readable plan.

> Status: v0.1 — read-only. Nothing is deleted, and no media leaves the Mac.
> The apply/undo step (PhotoKit `deleteAssets` → Recently Deleted) lands in v0.2.

## Why

Consecutive shots of the same scene are usually not iOS "bursts" (burst metadata
is often absent), so time + visual similarity is required. A 40-asset event
often collapses to ~20 clusters, making the review a handful of decisions
instead of 40.

## Requirements

- macOS with a Photos library (tested on macOS 27 / M5)
- Python 3.11+
- `ffmpeg` for video poster frames (`brew install ffmpeg`)
- Optional: Swift toolchain for the PhotoKit bridge (see below)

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

# Explicit range, 30-minute event gap
python -m photo_curator analyze --from 2026-08-09 --to 2026-08-10 --gap 30 --event 0
```

Open `report/index.html` in a browser. Uncheck a card (or click its image) to
trash it; keep it checked to keep it. **Export plan JSON** saves
`plan-edited.json`. `report/plan.json` is the generated default plan.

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
| Score | 0.25 Apple aesthetic/curation + 0.30 sharpness + 0.12 exposure + 0.12 face area + rest |
| Select | Greedy MMR across clusters: keep up to `--keep` photos and `--keep-videos` videos |
| Report | Static HTML + `plan.json`; no server, no CDN, no network |

Protected by default (never proposed for trash): **favorites**, **edited**
assets, and anything that could not be rendered. A protected asset still counts
toward the quota, so "keep 3" means 3 total keepers per event.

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
```

If it prints `"status": "denied"`, grant Photos access to your terminal (or
VS Code) in System Settings, or keep using AppleScript. In `auto` mode the tool
falls back automatically.

Exports are cached in `~/Library/Caches/photobuddy/thumbs/<uuid>.jpg`, keyed by
the asset's adjustment timestamp. Re-running an analyzed event takes < 1 s.

## Limitations (v0.1)

- Read-only: no deletion, no album writes, no undo (that is v0.2).
- Hidden assets excluded (`--include-hidden` exists but is not the Vault flow).
- No Vision face/smile/eye scoring yet; face area comes from Apple's metadata.
- Event segmentation is time/GPS only; it does not understand "orchestra
  performance" semantically.
- One event at a time; default cap 400 assets (`--max-assets`).
- AppleScript export of iCloud-only videos can take ~1 minute each; cached.
- `Photos.sqlite` is undocumented. The adapter checks the schema and fails with
  a clear message if macOS changes it. PhotoKit remains the source of truth.

## Privacy

- The database is opened read-only (`mode=ro`). No writes.
- No network calls are made by this tool. Cloud LLM use is not implemented.
- `report/` and the cache contain personal thumbnails. Keep them local; both are
  git-ignored.
- The public repository contains code only — never a catalog, thumbnails,
  filenames, or plans.

## Layout

```text
photo_curator/
├── photo_curator/       # CLI, db, events, cluster, score, select, report
├── swift/photokit-bridge/  # PhotoKit CLI (enumerate/render/count)
├── tests/               # synthetic fixtures only
└── requirements.txt
```

## Roadmap

- **v0.2** — apply/undo via PhotoKit, Vision face/eye/smile scoring, video
  stability, MCP tools.
- **v0.3** — shared catalog + Vault (hidden media) engine; see the PhotoBuddy
  design book in the private Obsidian vault.
