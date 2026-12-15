#!/bin/zsh
# One-time setup:
#   1. LaunchAgent: keeps the planner server running from login (restarts if it crashes).
#   2. sleepwatcher hook: opens the planner the first time you wake the Mac each morning.
# Undo with: ./scripts/uninstall.sh
set -e
DIR="$(cd "$(dirname "$0")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/com.planner.server.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$DIR/data"
[ -d "$DIR/.venv" ] || { /opt/homebrew/bin/python3.12 -m venv "$DIR/.venv" && "$DIR/.venv/bin/pip" install -q -r "$DIR/requirements.txt"; }

cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.planner.server</string>
  <key>ProgramArguments</key><array><string>$DIR/scripts/start.sh</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DIR/data/server.log</string>
  <key>StandardErrorPath</key><string>$DIR/data/server.log</string>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/com.planner.server" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "✓ server running at http://127.0.0.1:8765 (starts at login)"

# Open-on-wake via sleepwatcher (runs ~/.wakeup on every wake).
if ! command -v sleepwatcher >/dev/null && [ ! -x /opt/homebrew/sbin/sleepwatcher ]; then
  echo "Installing sleepwatcher (Homebrew)…"; brew install sleepwatcher
fi
if [ -f "$HOME/.wakeup" ] && ! grep -q planner "$HOME/.wakeup"; then
  echo "⚠ ~/.wakeup already exists — add this line to it yourself: $DIR/scripts/on_wake.sh"
else
  printf '#!/bin/sh\n%s/scripts/on_wake.sh\n' "$DIR" > "$HOME/.wakeup"; chmod +x "$HOME/.wakeup"
fi
brew services start sleepwatcher >/dev/null 2>&1 || true
echo "✓ planner opens on the first wake each morning (4am–1pm)"
