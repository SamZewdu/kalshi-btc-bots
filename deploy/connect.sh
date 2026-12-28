#!/bin/bash
# Links this server to the Cloudflare tunnel. The token is typed here and never shown or saved anywhere else.
set -euo pipefail
read -rsp "Paste the tunnel token from Cloudflare, then press Return: " token; echo
[[ $token == ey* ]] || { echo "That doesn't look like a tunnel token. It starts with ey."; exit 1; }
cloudflared service uninstall >/dev/null 2>&1 || true
cloudflared service install "$token" >/dev/null; sleep 5
systemctl is-active -q cloudflared && echo "Connected."
