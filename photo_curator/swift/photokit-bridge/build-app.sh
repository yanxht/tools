#!/bin/bash
# Build a small app bundle so macOS can grant Photos access to a stable identity.
set -euo pipefail
cd "$(dirname "$0")"
APP="PhotoBuddy Bridge.app"
BIN=".build/photokit-bridge"
if [ ! -x "$BIN" ]; then
  echo "Build the bridge first:" >&2
  echo "  swiftc -O -swift-version 5 main.swift -o .build/photokit-bridge -framework Photos -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker Info.plist" >&2
  exit 1
fi
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS"
cp "$BIN" "$APP/Contents/MacOS/photokit-bridge"
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleIdentifier</key><string>local.photobuddy.photokit-bridge</string>
  <key>CFBundleName</key><string>PhotoBuddy Bridge</string>
  <key>CFBundleDisplayName</key><string>PhotoBuddy Bridge</string>
  <key>CFBundleExecutable</key><string>photokit-bridge-runner</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.2</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>LSUIElement</key><true/>
  <key>NSPhotoLibraryUsageDescription</key>
  <string>PhotoBuddy reads your photo library locally to organize and deduplicate photos. Nothing leaves this Mac.</string>
  <key>NSPhotoLibraryAddUsageDescription</key>
  <string>PhotoBuddy manages albums and Recently Deleted locally.</string>
</dict>
</plist>
PLIST
cat > "$APP/Contents/MacOS/photokit-bridge-runner" <<'SH'
#!/bin/bash
OUT="${PHOTOKIT_OUT:-/tmp/photokit-bridge.out}"
DIR="$(cd "$(dirname "$0")" && pwd)"
"$DIR/photokit-bridge" "$@" > "$OUT" 2>&1
echo "__EXIT__=$?" >> "$OUT"
SH
chmod +x "$APP/Contents/MacOS/photokit-bridge-runner"
codesign --force --deep --sign - "$APP" 2>/dev/null || true
echo "Built $APP"
