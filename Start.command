#!/bin/bash
# Double-click this on a Mac to start the bots. The first time, it downloads what they need into this folder, which takes a few minutes.
# It places no real bets. Those stay off until you connect your own Kalshi account on the page and switch them on there.
cd "$(dirname "$0")" || exit 1
finish() { echo; echo "$1"; [ -t 0 ] && read -r -p "Press Return to close." _; exit 1; }
[ "$(uname)" = Darwin ] || finish "This starts on a Mac only."
PAGE=http://localhost:8777

UV=$(command -v uv || echo "$PWD/.tools/uv")
if [ ! -x "$UV" ]; then
  echo "Getting uv, the free tool that installs Python and the rest (https://docs.astral.sh/uv)..."
  curl -LsSf https://astral.sh/uv/install.sh | env UV_UNMANAGED_INSTALL="$PWD/.tools" sh || finish "That download didn't work. Check your internet and try again."
fi
echo "Checking that everything is installed..."
"$UV" sync --frozen --quiet || finish "The installation didn't work. Check your internet and try again."

mkdir -p data
( for _ in $(seq 90); do sleep 1; curl -fs -o /dev/null "$PAGE" && { [ -n "$NO_BROWSER" ] || open "$PAGE"; exit; }; done ) &
echo
echo "The bots are starting. Their page opens by itself at $PAGE"
echo "Keep this window open. To stop the bots, press Ctrl+C or close it."
echo
caffeinate -i "$UV" run --frozen python -m bot paper || finish "The bots stopped. The reason is in the lines above."
