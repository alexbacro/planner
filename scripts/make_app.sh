#!/bin/zsh
# Build Planner.app in ~/Applications: double-click (or Spotlight "Planner") starts the server if it isn't
# running, then opens http://localhost:8765 (localhost so the mic works). Re-run after moving this folder.
set -e
DIR="$(cd "$(dirname "$0")/.." && pwd)"
APP="$HOME/Applications/Planner.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Planner</string>
  <key>CFBundleDisplayName</key><string>Planner</string>
  <key>CFBundleIdentifier</key><string>local.planner.app</string>
  <key>CFBundleExecutable</key><string>Planner</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSUIElement</key><true/>
</dict></plist>
PLIST

cat > "$APP/Contents/MacOS/Planner" <<SH
#!/bin/zsh
PORT=\${PORT:-8765}
URL="http://localhost:\$PORT"
if ! /usr/bin/curl -s -o /dev/null --max-time 1 "\$URL/api/sample"; then
  cd "$DIR"
  nohup ./scripts/start.sh >> "$DIR/data/server.log" 2>&1 &
  for i in {1..40}; do
    /usr/bin/curl -s -o /dev/null --max-time 1 "\$URL/api/sample" && break
    sleep 0.25
  done
fi
open "\$URL"
SH
chmod +x "$APP/Contents/MacOS/Planner"

# Icon: a calendar-ish glyph rendered once with the system's Python-free tools.
if [ ! -f "$APP/Contents/Resources/icon.icns" ]; then
  TMP=$(mktemp -d)
  cat > "$TMP/icon.svg" <<'SVG'
<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">
  <rect x="64" y="64" width="896" height="896" rx="200" fill="#1d1d1b"/>
  <rect x="200" y="300" width="624" height="96" rx="48" fill="#6a4ce2"/>
  <rect x="200" y="456" width="440" height="96" rx="48" fill="#257de0"/>
  <rect x="200" y="612" width="540" height="96" rx="48" fill="#00b894"/>
  <rect x="200" y="768" width="300" height="56" rx="28" fill="#f47230"/>
</svg>
SVG
  qlmanage -t -s 1024 -o "$TMP" "$TMP/icon.svg" >/dev/null 2>&1 || true
  if [ -f "$TMP/icon.svg.png" ]; then
    mkdir "$TMP/icon.iconset"
    for s in 16 32 128 256 512; do
      sips -z $s $s "$TMP/icon.svg.png" --out "$TMP/icon.iconset/icon_${s}x${s}.png" >/dev/null
      sips -z $((s*2)) $((s*2)) "$TMP/icon.svg.png" --out "$TMP/icon.iconset/icon_${s}x${s}@2x.png" >/dev/null
    done
    iconutil -c icns "$TMP/icon.iconset" -o "$APP/Contents/Resources/icon.icns" || true
  fi
  rm -rf "$TMP"
fi
touch "$APP"
echo "✓ $APP — open it from Spotlight, Launchpad, or drag it to the Dock"
