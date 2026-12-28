#!/bin/bash
# Run once on the Mac, after the bots there are stopped: bash deploy/move_data.sh SERVER_ADDRESS
# Copies the bets, the sliders, the AI's log and the Obsidian pages to the server, then starts the bots there. Nothing on the Mac is changed.
set -euo pipefail
cd "$(dirname "$0")/.."; to=root@${1:?server address}
if pgrep -f "bot paper" >/dev/null; then echo "The bots are still running on this Mac. Stop them first, or both will bet."; exit 1; fi
if ssh "$to" test -s /opt/bots/app/data/paper_trades.csv && [ "${2:-}" != "--replace" ]; then echo "The server already has bets, so nothing was copied."; exit 1; fi
COPYFILE_DISABLE=1 tar czf - $(ls data/*_trades.csv data/{rule_tests,limit_test,skipped_markets,chance_looks,ai_log,ai_indicators}.csv data/*_waiting.json data/{eagerness,view_markets,view_lines}.json 2>/dev/null) vault | ssh "$to" 'tar xzf - -C /opt/bots/app --no-same-owner && chown -R bots:bots /opt/bots/app/data /opt/bots/app/vault && systemctl enable -q --now bots bots-update.timer && sleep 5 && systemctl is-active bots'
