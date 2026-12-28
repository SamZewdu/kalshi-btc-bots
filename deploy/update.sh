#!/bin/bash
# Runs every minute on the server. New code on GitHub is tested first, then started. If it doesn't stay up, the version before it comes back.
set -euo pipefail
HOME_DIR=${BOTS_HOME:-/opt/bots}; APP=$HOME_DIR/app; NEXT=$HOME_DIR/next; WAIT=${BOTS_WAIT:-60}
as() { if [ -n "${BOTS_TEST:-}" ]; then "$@"; else runuser -u bots -- env HOME="$HOME_DIR" PATH=/usr/local/bin:/usr/bin:/bin "$@"; fi; }
g() { as git -C "$APP" "$@"; }
restart() { ${BOTS_RESTART:-systemctl restart bots}; }
say() { as tee "$HOME_DIR/$1" >/dev/null; }
label() { TZ=${TZ:-America/Denver} date '+%b %-d, %-I:%M %p'; }

g fetch -q origin main
old=$(g rev-parse HEAD); new=$(g rev-parse origin/main)
[ "$old" = "$new" ] && exit 0
[ "$(cat "$HOME_DIR/bad" 2>/dev/null || true)" = "$new" ] && exit 0
fail() { echo "$new" | say bad; echo "$1, $(label)" | say failed; echo "Not using ${new:0:7}: $1"; exit 0; }

# Try it out beside the running bots
g worktree prune; g worktree remove --force "$NEXT" 2>/dev/null || true
g worktree add -q --force --detach "$NEXT" "$new"
(cd "$NEXT" && as uv sync -q --frozen) || fail "it couldn't be installed"
(cd "$NEXT" && as .venv/bin/python -m pytest -q tests) || fail "its tests failed"

# A restart loses an offer that is still waiting to fill, so let that finish first (a minute at most)
for _ in $(seq 1 30); do
  as "$APP/.venv/bin/python" - "$APP/data/limit_test.csv" <<'P' && break
import csv, os, sys
sys.exit(os.path.exists(sys.argv[1]) and any(not r["result"] and not r["seconds_to_fill"] for r in csv.DictReader(open(sys.argv[1]))))
P
  sleep 5
done

use() { g reset -q --hard "$1"; (cd "$APP" && as uv sync -q --frozen); restart; }
healthy() {      # started, and still looking at the market a minute later
  local began; began=$(date +%s); sleep "$WAIT"
  as "$APP/.venv/bin/python" -c 'import os,sys; p=sys.argv[1]; sys.exit(not (os.path.exists(p) and os.path.getmtime(p) > float(sys.argv[2])+float(sys.argv[3])/2))' "$APP/data/alive" "$began" "$WAIT"
}
if use "$new" && healthy; then label | say version; : | say failed; echo "Now running ${new:0:7}"
else use "$old"; fail "it didn't stay up"; fi
