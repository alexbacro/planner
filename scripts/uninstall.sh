#!/bin/zsh
launchctl bootout "gui/$(id -u)/com.planner.server" 2>/dev/null; rm -f "$HOME/Library/LaunchAgents/com.planner.server.plist"
grep -q planner "$HOME/.wakeup" 2>/dev/null && rm -f "$HOME/.wakeup"
echo "Removed LaunchAgent and wake hook (sleepwatcher itself left installed: brew services stop sleepwatcher)."
