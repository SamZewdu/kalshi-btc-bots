#!/bin/bash
# Sets up a new Ubuntu 24.04 server. Safe to run again.
# As root: SITE_HOST=... TEAM_DOMAIN=... ACCESS_AUD=... OWNER_EMAIL=... bash setup.sh
set -euo pipefail
REPO=${REPO:-git@github.com:SamZewdu/kalshi-bots.git}
: "${SITE_HOST:?}" "${TEAM_DOMAIN:?}" "${ACCESS_AUD:?}" "${OWNER_EMAIL:?}"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q; apt-get install -yq git curl ca-certificates ufw unattended-upgrades

# Only SSH is open. The page has no open port: Cloudflare's connector reaches out from here instead
ufw allow OpenSSH; ufw --force enable
if [ ! -e /swapfile ]; then fallocate -l 2G /swapfile; chmod 600 /swapfile; mkswap /swapfile; echo '/swapfile none swap sw 0 0' >> /etc/fstab; fi
swapon -a
timedatectl set-timezone America/Denver      # the bots' daily limits reset at Sam's midnight

id bots >/dev/null 2>&1 || useradd --system --create-home --home-dir /opt/bots --shell /usr/sbin/nologin bots
as() { runuser -u bots -- env HOME=/opt/bots PATH=/usr/local/bin:/usr/bin:/bin "$@"; }
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh

# A key that can only read this one repository
as mkdir -p -m 700 /opt/bots/.ssh
[ -e /opt/bots/.ssh/id_ed25519 ] || as ssh-keygen -q -t ed25519 -N '' -C bots-server -f /opt/bots/.ssh/id_ed25519
curl -fsS https://api.github.com/meta | python3 -c 'import json,sys; [print("github.com", k) for k in json.load(sys.stdin)["ssh_keys"]]' | as tee /opt/bots/.ssh/known_hosts >/dev/null
if ! as git ls-remote -q "$REPO" >/dev/null 2>&1; then
  echo "Add this as a read-only deploy key on the repository, then run this again:"; cat /opt/bots/.ssh/id_ed25519.pub; exit 3
fi
[ -e /opt/bots/app ] || as git clone -q -b main "$REPO" /opt/bots/app
cd /opt/bots/app; as uv sync -q --frozen; as mkdir -p data vault

echo "Can this server see the prices?"
as .venv/bin/python -m deploy.check_feeds || { echo "A price the bots need is blocked here, so stopping."; exit 4; }

(umask 077; printf 'SITE_HOST=%s\nTEAM_DOMAIN=%s\nACCESS_AUD=%s\nOWNER_EMAIL=%s\nPORT=8080\nTZ=America/Denver\n' "$SITE_HOST" "$TEAM_DOMAIN" "$ACCESS_AUD" "$OWNER_EMAIL" > /etc/bots.env)
install -m 755 deploy/update.sh /usr/local/sbin/bots-update
install -m 755 deploy/connect.sh /usr/local/sbin/connect-cloudflare
install -m 644 deploy/bots.service deploy/bots-update.service deploy/bots-update.timer /etc/systemd/system/

curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg -o /usr/share/keyrings/cloudflare-main.gpg
echo 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main' > /etc/apt/sources.list.d/cloudflared.list
apt-get update -q; apt-get install -yq cloudflared
systemctl daemon-reload
echo "Ready. Next: copy the past bets over (deploy/move_data.sh), which also starts the bots."
