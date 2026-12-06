# Targeted Douyin video download on macOS

This is an agent playbook for downloading **one specified video**, not syncing
an entire collection. The tested fallback uses a collection response already
cached by the signed-in Douyin desktop app, then passes just the matching post
to the existing `magpie_douyin` f2 downloader. It does not depend on the app's
download button. Use it only for content the user is authorized to access and
save. Do not circumvent access controls or DRM.

The cache format and Douyin's APIs are implementation details and may change.
This is not a standalone utility and is not guaranteed to work for every post.

## Prerequisites

- macOS with the official **Douyin desktop app**, signed in to the account that
  can view the target. An app login is not automatically a browser login.
- The target is a **video**, saved in a known named collection in that account.
  Open that collection in the app and make sure the target is visible. This
  populates a recent cached collection response; if the post is on a different
  page, scroll to it. Do not bulk-download the collection.
- A share URL or the permanent numeric `aweme_id`, the collection name and,
  before downloading, its verified numeric collection ID. Also identify the
  account folder name used by the local archive. Never assume a collection ID
  or account name from a previous run.
- A separate local checkout of `magpie_douyin`, including
  `collect_douyin.py`, its `private/` archive and `environment.yml`. It is
  **not** included in this repository. The recipe below defaults to
  `~/Project/magpie_douyin`; adjust `MAGPIE_DOUYIN` if needed.
- The project's conda environment (`douyin`, Python 3.11, `f2==0.0.1.7`, and
  `browser-cookie3`), Node.js with built-in Brotli support, and `ffprobe` on
  `PATH`. Create the environment from the project's `environment.yml` if it
  does not already exist. The recipe uses f2's current private Python APIs;
  another f2 version may require adaptation.
- Access to the app's local cookie database and its macOS Keychain item. The
  tested app used Keychain service `douyin Safe Storage`, account `douyin`.
  Allow or decline any native Keychain prompt yourself; never bypass a denial.
  For UI navigation, the agent needs approved Computer Use and the required
  macOS permissions, or the user can navigate the app.
- A network connection to Douyin and its video CDN, enough disk space for the
  video, and a user-approved destination.

For an existing checkout, create the environment only if it is missing:

```bash
cd "$HOME/Project/magpie_douyin"  # or your actual checkout
conda env create -f environment.yml
conda run -n douyin python -c 'import f2, browser_cookie3'
node --version
ffprobe -version
```

**Privacy:** Cookies, Keychain material, signed media URLs, raw cached responses,
logs, and archive manifests can contain sensitive account information. Keep
them local; never paste them into chat, pass cookies as command-line arguments,
commit them, or send them to a third-party service. The commands below print
only IDs and the verified output filename, but f2 may log signed URLs on
failure; treat its console output and `logs/` as private.

## 1. Identify the exact target

Resolve a share link through its redirect and extract the video ID; do not
assume the short-link token is the video ID. For example:

```bash
curl -sSI --max-time 25 'https://v.douyin.com/<share-token>/' \
  | grep -i '^location:'
```

The `location` may include tracking parameters: inspect it locally and do not
publish it. The numeric ID is normally in `/share/video/<aweme_id>/` or
`/video/<aweme_id>`. Confirm that the app's title and author match the user's
request, and check the archive for that ID before downloading.

If the normal project workflow works, prefer it: the project documents
`collect_douyin.py` and f2's single-video and collection APIs. However, **do
not** run the project’s whole-collection `download` command merely to obtain
one post. In the verified run both f2's collection and single-video API calls,
and yt-dlp's Douyin extractor, received HTTP 403 even with the current app
cookies. A 403 does not by itself prove the cookies are expired.

## 2. Open the collection and locate the cached response

The tested app stored Chromium Simple Cache entries under:

```text
~/Library/Application Support/抖音/Cache/Cache_Data/
```

The relevant request was `/aweme/v1/web/collects/video/list/`, and its Brotli
response contained an `aweme_list` with the full video metadata. The request
key contained `collects_id`. Cache entries have opaque filenames; the target ID
may appear **only in the compressed response**, not the filename or request
key. Searching the raw files for the ID is therefore insufficient.

The following scans locally, prints only matching collection IDs, and, once
`COLLECTION_ID` is set, writes just the selected post to a private temporary
file. It handles the observed Chromium Simple Cache version 5 layout and
Brotli/gzip response bodies. It is intentionally limited to collection
responses, and it fails if the ID or collection does not match.

In one shell session, set the placeholders, then run the block. First leave
`COLLECTION_ID` empty to discover candidate IDs. Verify the desired collection
ID independently from the app/project collection listing. Then set it and
rerun the Node block. If the post appears in multiple collections, do not
guess which ID belongs to the requested collection.

```bash
export MAGPIE_DOUYIN="$HOME/Project/magpie_douyin"
export VIDEO_ID='<numeric-aweme-id>'
export COLLECTION_ID=''  # set after independently verifying the collection
export ACCOUNT_FOLDER='<local-archive-account-folder>'
export COLLECTION_NAME='<collection-name>'
umask 077
export CANDIDATE_FILE="$(mktemp "${TMPDIR:-/tmp}/douyin-post.XXXXXXXX")"
trap 'rm -f "$CANDIDATE_FILE"' EXIT

node <<'NODE'
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');

const id = process.env.VIDEO_ID;
const selected = process.env.COLLECTION_ID;
if (!/^\d+$/.test(id || '')) throw new Error('Set numeric VIDEO_ID');
if (selected && !/^\d+$/.test(selected)) throw new Error('Invalid COLLECTION_ID');
const dir = path.join(require('os').homedir(),
  'Library/Application Support/抖音/Cache/Cache_Data');
const matches = [];
for (const name of fs.readdirSync(dir)) {
  if (!name.endsWith('_0')) continue;
  const file = path.join(dir, name);
  let buf, stat;
  try {
    stat = fs.statSync(file);
    if (stat.size > 8000000) continue;
    buf = fs.readFileSync(file);
  }
  catch (error) { console.error(`Cannot read cache entry ${name}: ${error.message}`); continue; }
  if (buf.length < 24 || buf.readBigUInt64LE(0) !== 0xfcfb6d1ba7725c30n ||
      buf.readUInt32LE(8) !== 5) continue;
  const keyLength = buf.readUInt32LE(12);
  if (keyLength > 10000 || 24 + keyLength >= buf.length) continue;
  const key = buf.subarray(24, 24 + keyLength).toString('utf8');
  if (!key.includes('/aweme/v1/web/collects/video/list/')) continue;
  const start = key.indexOf('https://');
  if (start < 0) continue;
  let url;
  try { url = new URL(key.slice(start)); } catch { continue; }
  const cid = url.searchParams.get('collects_id');
  if (!cid || !/^\d+$/.test(cid)) continue;
  let body;
  try {
    const data = buf.subarray(24 + keyLength);
    if (buf.includes(Buffer.from('content-encoding:br'))) body = zlib.brotliDecompressSync(data);
    else if (buf.includes(Buffer.from('content-encoding:gzip'))) body = zlib.gunzipSync(data);
    else continue;
    const response = JSON.parse(body);
    if (response.status_code !== 0 || !Array.isArray(response.aweme_list)) continue;
    const posts = response.aweme_list.filter(post => String(post.aweme_id) === id);
    if (posts.length === 1 && posts[0].video) matches.push({cid, post: posts[0], mtime: stat.mtimeMs});
  } catch (error) {
    console.error(`Could not decode collection cache entry ${name}: ${error.message}`);
  }
}
const ids = [...new Set(matches.map(item => item.cid))];
console.log(`Matching collection IDs: ${ids.join(', ') || '(none)'}`);
if (!selected) {
  console.log('Verify the desired ID, set COLLECTION_ID, and rerun this block.');
  process.exitCode = 1;
} else {
  const candidates = matches.filter(item => item.cid === selected)
    .sort((a, b) => b.mtime - a.mtime);
  if (!candidates.length) throw new Error('No matching post in the selected collection cache');
  fs.writeFileSync(process.env.CANDIDATE_FILE, JSON.stringify({
    collection_id: selected, aweme_list: [candidates[0].post],
    status_code: 0, has_more: 0, cursor: 0
  }), {mode: 0o600});
  console.log('Selected one matching cached post; media URLs remain private.');
}
NODE
```

The newest cached response is preferred, but its signed media URLs can still
expire. If no entry matches, open the correct collection and scroll to the
post again; verify the ID, account, and app cache path. Do not substitute a
different post, scrape unrelated account data, or assume a stale cache is
complete. If the cache encoding/layout has changed, stop and investigate.
This example skips cache entries over 8 MB; an unusually large response
requires inspecting or adjusting that limit.

## 3. Download only that item using the existing project

With the same shell variables and private temporary file, run the following
from the `magpie_douyin` project. It reads the app cookies locally, filters the
cached response with f2's `UserCollectionFilter`, and invokes the same
`DouyinDownloader.create_download_tasks` used by `collect_douyin.py`. Only
video is requested; covers, captions and music are disabled.

```bash
cd "$MAGPIE_DOUYIN"
conda run -n douyin python - <<'PY'
import asyncio
import json
import os
from pathlib import Path
import subprocess

import browser_cookie3
import collect_douyin as project
from f2.apps.douyin.dl import DouyinDownloader
from f2.apps.douyin.filter import UserCollectionFilter

video_id = os.environ["VIDEO_ID"]
collection_id = os.environ["COLLECTION_ID"]
account = os.environ["ACCOUNT_FOLDER"]
collection = os.environ["COLLECTION_NAME"]
for name in (account, collection):
    if not name or name in (".", "..") or "/" in name:
        raise ValueError("Account and collection must each be one folder name")
if not video_id.isdigit() or not collection_id.isdigit():
    raise ValueError("Video and collection IDs must be numeric")

cached = json.loads(Path(os.environ["CANDIDATE_FILE"]).read_text(encoding="utf-8"))
if cached["collection_id"] != collection_id:
    raise ValueError("Cached collection does not match COLLECTION_ID")
posts = UserCollectionFilter(cached)._to_list()
if len(posts) != 1 or str(posts[0]["aweme_id"]) != video_id:
    raise ValueError("Cached post does not match VIDEO_ID")

output = project.DEFAULT_PRIVATE / "douyin" / account / collection
existing = list(output.glob(f"*{video_id}*.mp4")) if output.exists() else []
if existing:
    raise FileExistsError("A matching file already exists; verify it instead of overwriting")

cookie_db = Path.home() / "Library/Application Support/抖音/Cookies"
jar = browser_cookie3.ChromiumBased(
    "douyin", cookie_file=str(cookie_db), domain_name="douyin.com",
    osx_key_service="douyin Safe Storage", osx_key_user="douyin"
).load()
cookies = [c for c in jar if c.domain == ".douyin.com"]
if not {"sessionid", "sid_guard"}.issubset({c.name for c in cookies}):
    raise RuntimeError("The app cookie store has no recognizable signed-in session")
cookie = "; ".join(f"{c.name}={c.value}" for c in cookies)
project._disable_bark()
options = {
    "headers": dict(project._HEADERS),
    "proxies": {"http://": None, "https://": None},
    "timeout": 30, "cookie": cookie, "naming": project.DEFAULT_NAMING,
    "folderize": False, "cover": False, "desc": False, "music": False,
    "interval": "all", "mode": "collects",
}
output.mkdir(parents=True, exist_ok=True)
asyncio.run(DouyinDownloader(options).create_download_tasks(options, posts, output))

# f2 may report completion even when no usable file was produced.
files = list(output.glob(f"*{video_id}*.mp4"))
if len(files) != 1 or files[0].stat().st_size == 0:
    raise RuntimeError("Expected exactly one nonempty MP4 for the requested ID")
probe = subprocess.run(
    ["ffprobe", "-v", "error", "-show_entries",
     "format=duration:stream=codec_type,width,height", "-of", "json", str(files[0])],
    check=True, capture_output=True, text=True,
)
info = json.loads(probe.stdout)
duration = float(info["format"]["duration"])
expected = cached["aweme_list"][0]["video"]["duration"] / 1000
if not any(s.get("codec_type") == "video" for s in info["streams"]):
    raise RuntimeError("Downloaded file has no video stream")
if abs(duration - expected) > 2:
    raise RuntimeError(f"Duration mismatch: file={duration:.1f}s, expected={expected:.1f}s")
print(f"Verified: {files[0]} ({duration:.1f}s)")
print("Stream types:", ", ".join(s["codec_type"] for s in info["streams"]))
PY
```

The tested layout is
`private/douyin/<account>/<collection>/{uid}_{nickname}_{create}_{aweme_id}_video.mp4`.
The downloader may update its local f2 user database. This recipe deliberately
does not add the video to the collection manifest automatically.

## 4. Verify and record the result

Check `ffprobe` output, file size, expected duration and whether audio is
present when the original has audio. If possible, decode or play portions at
the beginning and end; a parseable MP4 alone does not prove all frames are
intact. Confirm the title/author in the app and that the ID in the filename
matches the request. Report the actual local file to the user.

Only after verification, update the existing
`private/douyin_manifest.json` under the **verified collection ID**, adding
only this video ID to its `downloaded` list. Preserve all other collections
and entries; do not mark the whole collection as downloaded or set a successful
full-sync timestamp. Validate existing JSON instead of treating a corrupt file
as empty. This prevents later incremental syncs from fetching this video again.
If the collection ID is unverified, leave the manifest unchanged and explain
that a later sync may download a duplicate.

After independently verifying the file and collection, the following records
the single ID. Run it from the same shell; do not run it concurrently with a
collection sync. It refuses to replace malformed manifest data.

```bash
cd "$MAGPIE_DOUYIN"
conda run -n douyin python - <<'PY'
import json
import os
from pathlib import Path
import tempfile

import collect_douyin as project

video_id = os.environ["VIDEO_ID"]
collection_id = os.environ["COLLECTION_ID"]
if not video_id.isdigit() or not collection_id.isdigit():
    raise ValueError("Video and collection IDs must be numeric")
cached = json.loads(Path(os.environ["CANDIDATE_FILE"]).read_text(encoding="utf-8"))
if cached["collection_id"] != collection_id or len(cached["aweme_list"]) != 1:
    raise ValueError("Cached collection or post count does not match")
if str(cached["aweme_list"][0]["aweme_id"]) != video_id:
    raise ValueError("Cached video ID does not match")
manifest_path = project.MANIFEST_PATH
manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
if not isinstance(manifest, dict):
    raise ValueError("Manifest must be an object")
entry = manifest.setdefault(collection_id, {"downloaded": [], "last_run": None})
if not isinstance(entry, dict) or not isinstance(entry.get("downloaded"), list):
    raise ValueError("Collection manifest must contain a downloaded list")
if not all(isinstance(item, str) for item in entry["downloaded"]):
    raise ValueError("Manifest download IDs must be strings")
entry["downloaded"] = sorted(set(entry["downloaded"]) | {video_id})
manifest_path.parent.mkdir(parents=True, exist_ok=True)
temp_path = None
try:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=manifest_path.parent,
                                     prefix=".douyin-manifest-", delete=False) as temp:
        temp_path = Path(temp.name)
        json.dump(manifest, temp, ensure_ascii=False, indent=2)
    os.replace(temp_path, manifest_path)
finally:
    if temp_path is not None and temp_path.exists():
        temp_path.unlink()
print("Recorded one verified video in the collection manifest.")
PY
```

The temporary file is removed by the shell's `EXIT` trap. If execution is
interrupted before the trap runs, remove that exact file manually. Never
include it, cookies, or local logs in a commit.

## Troubleshooting

| Symptom | Action |
|---|---|
| f2 or yt-dlp returns 403 | Confirm the app can view the post; use the local cached collection response rather than claiming the cookie must be expired. Do not repeatedly retry or bypass an access restriction. |
| No matching cache entry | Open the correct signed-in account and collection, scroll to the video, and repeat the scan. Verify the permanent ID and cache path. |
| Multiple collection IDs | Independently identify the requested collection; never choose one arbitrarily. |
| Keychain access denied or cookie decrypt fails | Ask the user to grant legitimate access or provide an approved local cookie source; do not print credentials or bypass the prompt. |
| CDN link expired, 403, or no file | Refresh the collection in the app and rescan for a newer response. Cached URLs are temporary. Report failure if no valid media can be fetched. |
| MP4 absent, truncated, wrong duration, or missing expected audio | Do not update the manifest. Inspect private f2 logs and retry only after identifying the problem. |
| Photo post or protected/unavailable content | This video-only recipe does not apply; stop and explain the limitation. |

Verified with macOS, the Douyin desktop app, f2 0.0.1.7, a cached
`collects/video/list` response, and an MP4 checked with `ffprobe`. This
demonstrates one successful case, not a guarantee of future access.
