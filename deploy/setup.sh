#!/bin/bash
# Sets up a new Ubuntu 24.04 server. Safe to run again.
# As root, after: tailscale up --ssh --hostname=bots
set -euo pipefail
REPO=${REPO:-git@github.com:SamZewdu/kalshi-bots.git}

# The page's address and the one person allowed in: whoever signed this server in to Tailscale
command -v tailscale >/dev/null || { echo "Install Tailscale first."; exit 2; }
read -r SITE_HOST OWNER_LOGIN < <(tailscale status --json | python3 -c 'import json,sys; d=json.load(sys.stdin); m=d["Self"]; print(m["DNSName"].rstrip("."), d["User"][str(m["UserID"])]["LoginName"])')
[[ $SITE_HOST == *.ts.net && -n $OWNER_LOGIN && $OWNER_LOGIN != tagged-devices ]] || { echo "Sign this server in first: tailscale up --ssh --hostname=bots"; exit 2; }
export DEBIAN_FRONTEND=noninteractive
apt-get update -q; apt-get install -yq git curl ca-certificates ufw unattended-upgrades

# Nothing is open to the internet, not even SSH. Only the owner's Tailscale devices can reach this server
ufw default deny incoming; ufw allow in on tailscale0; ufw allow 41641/udp; ufw --force enable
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

(umask 077; printf 'SITE_HOST=%s\nOWNER_LOGIN=%s\nPORT=8080\nTZ=America/Denver\n' "$SITE_HOST" "$OWNER_LOGIN" > /etc/bots.env)
install -m 755 deploy/update.sh /usr/local/sbin/bots-update
install -m 644 deploy/bots.service deploy/bots-update.service deploy/bots-update.timer /etc/systemd/system/

systemctl daemon-reload
tailscale serve --bg 127.0.0.1:8080      # if it prints a link, HTTPS still has to be turned on there
echo "Ready at https://$SITE_HOST. Next: copy the past bets over (deploy/move_data.sh), which also starts the bots."
