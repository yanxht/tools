from __future__ import annotations

import json
import shutil
from datetime import datetime
from html import escape
from pathlib import Path

from .models import Asset, Cluster, Event

_CSS = """
:root { color-scheme: light dark; --bg:#f5f5f7; --card:#fff; --ink:#1d1d1f;
        --muted:#6e6e73; --line:#d2d2d7; --keep:#1a7f37; --trash:#c62828;
        --protected:#8a5a00; --unanalyzed:#5a5a5a; --accent:#0a66c2; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#111; --card:#1c1c1e; --ink:#f2f2f7; --muted:#a1a1a6;
          --line:#3a3a3c; --accent:#4c9aff; }
}
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink);
       font:14px/1.45 -apple-system,BlinkMacSystemFont,"SF Pro Text",Segoe UI,sans-serif; }
header { padding:28px 32px 16px; max-width:1400px; margin:0 auto; }
h1 { font-size:24px; margin:0 0 6px; letter-spacing:-.02em; }
.sub { color:var(--muted); margin:0 0 14px; }
.chips { display:flex; gap:8px; flex-wrap:wrap; margin:12px 0; }
.chip { padding:5px 10px; border:1px solid var(--line); border-radius:999px; background:var(--card); }
.chip b { font-variant-numeric: tabular-nums; }
.warn { margin:12px 0; padding:10px 12px; border-radius:10px; background:#fff4e5;
        color:#6a4200; border:1px solid #f0c48a; }
@media (prefers-color-scheme: dark) { .warn { background:#3a2a12; color:#ffd9a8; border-color:#6a4a1a; } }
.toolbar { display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin:14px 0; }
button { font:inherit; padding:7px 12px; border-radius:9px; border:1px solid var(--line);
         background:var(--card); color:var(--ink); cursor:pointer; }
button.primary { background:var(--accent); border-color:var(--accent); color:#fff; }
button:hover { filter:brightness(.97); }
main { max-width:1400px; margin:0 auto; padding:0 32px 80px; }
h2.section { font-size:18px; margin:28px 0 10px; }
section.cluster { background:var(--card); border:1px solid var(--line); border-radius:14px;
                  padding:14px; margin:12px 0; }
section.cluster h3 { margin:0 0 4px; font-size:15px; display:flex; gap:10px; flex-wrap:wrap; align-items:baseline; }
section.cluster .meta { color:var(--muted); font-size:12px; }
.cluster-actions { margin:6px 0 10px; display:flex; gap:6px; }
.grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(190px,1fr)); gap:10px; }
.card { border:1px solid var(--line); border-radius:10px; overflow:hidden; position:relative;
        background:var(--bg); }
.card img { width:100%; height:150px; object-fit:cover; display:block; background:#8882; }
.card .body { padding:7px 9px 9px; }
.card .row { display:flex; justify-content:space-between; gap:6px; align-items:center; }
.card .name { font-size:11px; color:var(--muted); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.badge { font-size:10px; font-weight:600; text-transform:uppercase; letter-spacing:.03em;
         padding:2px 6px; border-radius:999px; border:1px solid currentColor; }
.badge.keep { color:var(--keep); } .badge.trash { color:var(--trash); }
.badge.protected { color:var(--protected); } .badge.unanalyzed { color:var(--unanalyzed); }
.card[data-decision="trash"] { opacity:.62; }
.card[data-decision="trash"] img { filter:grayscale(.7); }
.reason { font-size:11px; color:var(--muted); margin-top:4px; min-height:2.4em; }
.bars { display:flex; gap:3px; margin-top:6px; }
.bars i { height:3px; border-radius:2px; background:var(--accent); opacity:.75; display:block; }
label.check { position:absolute; top:6px; left:6px; z-index:3; background:#0008; color:#fff;
              border-radius:6px; padding:2px 5px; font-size:11px; cursor:pointer; }
.card img { cursor:pointer; }
input[type=checkbox] { vertical-align:middle; }
.hidden { display:none !important; }
footer { color:var(--muted); font-size:12px; padding:0 32px 40px; max-width:1400px; margin:0 auto; }
"""

_JS = """
const plan = JSON.parse(document.getElementById('plan-data').textContent);
const byUuid = new Map(plan.decisions.map(d => [d.uuid, d]));
function refresh() {
  let keep = 0, trash = 0;
  document.querySelectorAll('.card').forEach(card => {
    const cb = card.querySelector('input.dec');
    const uuid = card.dataset.uuid;
    const d = byUuid.get(uuid);
    const original = d ? (d.original_decision || 'keep') : 'keep';
    const next = cb.checked ? (original === 'protected' || original === 'unanalyzed' ? original : 'keep') : 'trash';
    if (d) d.decision = next;
    card.dataset.decision = next;
    card.dataset.filter = next;
    const badge = card.querySelector('.badge');
    badge.textContent = next;
    badge.className = 'badge ' + next;
    if (next !== 'trash') keep++; else trash++;
  });
  document.getElementById('count-keep').textContent = keep;
  document.getElementById('count-trash').textContent = trash;
}
document.addEventListener('change', e => { if (e.target.matches('input.dec')) refresh(); });
document.addEventListener('click', e => {
  if (e.target.matches('.card img')) {
    const cb = e.target.closest('.card').querySelector('input.dec');
    cb.checked = !cb.checked;
    refresh();
  }
});
document.querySelectorAll('.filter').forEach(btn => btn.addEventListener('click', () => {
  const f = btn.dataset.filter;
  document.querySelectorAll('.card').forEach(card => {
    card.classList.toggle('hidden', f !== 'all' && card.dataset.filter !== f);
  });
}));
document.querySelectorAll('[data-cluster-action]').forEach(btn => btn.addEventListener('click', () => {
  const sec = btn.closest('section.cluster');
  const keep = btn.dataset.clusterAction === 'keep';
  sec.querySelectorAll('input.dec').forEach(cb => { cb.checked = keep; });
  refresh();
}));
document.getElementById('export').addEventListener('click', () => {
  refresh();
  plan.exported_at = new Date().toISOString();
  const blob = new Blob([JSON.stringify(plan, null, 2)], {type:'application/json'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'plan-edited.json';
  a.click();
  URL.revokeObjectURL(a.href);
});
refresh();
"""


def _card(asset: Asset, thumb_available: bool) -> str:
    decision = asset.decision
    checked = "checked" if decision in ("keep", "protected", "unanalyzed") else ""
    if thumb_available:
        img = f'<img src="thumbs/{escape(asset.uuid)}.jpg" loading="lazy" alt="">'
    else:
        img = '<div style="height:150px;display:flex;align-items:center;justify-content:center;color:#888">no preview</div>'
    bits = ""
    if asset.breakdown:
        bars = "".join(
            f'<i style="width:{max(2, min(100, int(v * 46)))}px" title="{escape(k)} {v:.2f}"></i>'
            for k, v in asset.breakdown.items()
        )
        bits = f'<div class="bars">{bars}</div>'
    return f"""
    <article class="card" data-uuid="{escape(asset.uuid)}" data-decision="{decision}" data-filter="{decision}">
      <label class="check"><input type="checkbox" class="dec" {checked}> keep</label>
      {img}
      <div class="body">
        <div class="row"><span class="badge {decision}">{decision}</span><span class="name">{asset.date:%H:%M:%S}</span></div>
        <div class="row"><span class="name">{escape(asset.label)}</span><span class="name">score {asset.score:.2f}</span></div>
        {bits}
        <div class="reason">{escape(asset.reason)}</div>
      </div>
    </article>"""


def write_report(
    event: Event,
    clusters: list[Cluster],
    out_dir: Path,
    *,
    library: Path,
    keep_photos: int,
    keep_videos: int,
) -> dict:
    out_dir = Path(out_dir)
    thumbs_dir = out_dir / "thumbs"
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    available: set[str] = set()
    for a in event.assets:
        if a.image_path and Path(a.image_path).exists():
            target = thumbs_dir / f"{a.uuid}.jpg"
            if not target.exists():
                shutil.copy2(a.image_path, target)
            available.add(a.uuid)

    counts = {
        "total": len(event.assets),
        "keep": sum(1 for a in event.assets if a.decision == "keep"),
        "trash": sum(1 for a in event.assets if a.decision == "trash"),
        "protected": sum(1 for a in event.assets if a.decision == "protected"),
        "unanalyzed": sum(1 for a in event.assets if a.decision == "unanalyzed"),
    }
    plan = {
        "version": 1,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "library": str(library),
        "event": event.summary(),
        "policy": {"keep_photos": keep_photos, "keep_videos": keep_videos},
        "counts": counts,
        "decisions": [
            {
                "uuid": a.uuid,
                "local_id": a.local_id,
                "filename": a.filename,
                "kind": a.kind,
                "date": a.date.isoformat(timespec="seconds"),
                "decision": a.decision,
                "original_decision": a.decision,
                "reason": a.reason,
                "score": a.score,
                "breakdown": a.breakdown,
            }
            for a in sorted(event.assets, key=lambda x: x.date)
        ],
    }
    (out_dir / "plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False))
    (out_dir / "summary.json").write_text(json.dumps(counts, indent=2))

    sections: list[str] = []
    for kind, label in (("photo", "Photos"), ("video", "Videos")):
        kclusters = [c for c in clusters if c.kind == kind]
        if not kclusters:
            continue
        sections.append(f'<h2 class="section">{label} · {len(kclusters)} cluster(s)</h2>')
        for c in kclusters:
            best = c.best
            cards = "".join(_card(a, a.uuid in available) for a in sorted(c.assets, key=lambda x: x.date))
            sections.append(
                f"""
      <section class="cluster">
        <h3>{escape(c.id)} <span class="meta">{c.start:%H:%M:%S} · {len(c.assets)} item(s) · best {best.score:.2f}</span></h3>
        <div class="cluster-actions">
          <button data-cluster-action="keep">Keep all</button>
          <button data-cluster-action="trash">Trash all</button>
        </div>
        <div class="grid">{cards}</div>
      </section>"""
            )

    plan_json = json.dumps(plan, ensure_ascii=False).replace("</", "<\\/")
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PhotoBuddy Tidy · {escape(event.title)}</title>
<style>{_CSS}</style></head>
<body>
<header>
  <h1>Tidy · {escape(event.title)}</h1>
  <p class="sub">{event.start:%Y-%m-%d %H:%M} → {event.end:%H:%M} · {counts['total']} assets</p>
  <div class="chips">
    <span class="chip">keep <b id="count-keep">{counts['keep'] + counts['protected'] + counts['unanalyzed']}</b></span>
    <span class="chip">trash <b id="count-trash">{counts['trash']}</b></span>
    <span class="chip">protected <b>{counts['protected']}</b></span>
    <span class="chip">unanalyzed <b>{counts['unanalyzed']}</b></span>
    <span class="chip">policy <b>{keep_photos} photos + {keep_videos} videos</b></span>
  </div>
  <div class="warn"><b>Read-only.</b> Nothing has been deleted. Review the choices, export the plan, and apply it in a later step.</div>
  <div class="toolbar">
    <button class="filter" data-filter="all">All</button>
    <button class="filter" data-filter="keep">Keep</button>
    <button class="filter" data-filter="trash">Trash</button>
    <button class="filter" data-filter="protected">Protected</button>
    <button class="filter" data-filter="unanalyzed">Unanalyzed</button>
    <button class="primary" id="export">Export plan JSON</button>
  </div>
</header>
<main>{''.join(sections) if sections else '<p>No analyzable assets in this event.</p>'}</main>
<footer>
  Generated by PhotoBuddy Tidy {datetime.now():%Y-%m-%d %H:%M}. Thumbnails stay on this Mac.<br>
  Apply: <code>python -m photo_curator apply --plan plan.json --mode album</code>
  (dry run by default; add <code>--yes</code>; album mode is reversible).
</footer>
<script id="plan-data" type="application/json">{plan_json}</script>
<script>{_JS}</script>
</body></html>"""
    (out_dir / "index.html").write_text(html)
    return plan
