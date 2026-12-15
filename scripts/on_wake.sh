#!/bin/zsh
# Called by sleepwatcher on wake (and safe to call any time). Opens the planner once per morning.
DIR="$(cd "$(dirname "$0")/.." && pwd)"
STAMP="$DIR/data/.last_open"
H=$(date +%H); TODAY=$(date +%F)
[ "$H" -ge 4 ] && [ "$H" -lt 13 ] || exit 0
[ "$(cat "$STAMP" 2>/dev/null)" = "$TODAY" ] && exit 0
echo "$TODAY" > "$STAMP"
# Record the actual wake for the sleep log (ignored if no sleep was started).
curl -s -m 3 -X POST http://127.0.0.1:8765/api/sleep/woke -H 'Content-Type: application/json' -d '{}' >/dev/null
open "http://127.0.0.1:8765/"
