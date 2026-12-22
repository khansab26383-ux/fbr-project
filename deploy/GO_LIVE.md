# VPS Go-Live

Run the commands below from the project root on a fresh Debian VPS after DNS points `DOMAIN` to the server. They install the app under `/opt/eca`, keep SQLite on `/var/lib/eca`, and do not overwrite a database already on the VPS. Set `PROXY` to `caddy` or `nginx`; Caddy is the simpler default. Keep ports 80 and 443 open in the VPS firewall, and never expose 4173 publicly.

```bash
set -euo pipefail

DOMAIN=eca.example.com
LETSENCRYPT_EMAIL=admin@example.com
PROXY=caddy
PROJECT_SOURCE="$PWD"

sudo apt-get update
sudo apt-get install -y python3 python3-venv rsync openssl cron

if ! getent passwd eca >/dev/null; then
  sudo useradd --system --user-group --home-dir /opt/eca --shell /usr/sbin/nologin eca
fi
sudo install -d -o root -g eca -m 0750 /opt/eca
sudo rsync -a --exclude='/.venv/' --exclude='/backups/' --exclude='/database.db' "$PROJECT_SOURCE/" /opt/eca/

sudo install -d -o eca -g eca -m 0750 /var/lib/eca
if [ ! -e /var/lib/eca/database.db ] && [ -f "$PROJECT_SOURCE/database.db" ]; then
  sudo install -o eca -g eca -m 0600 "$PROJECT_SOURCE/database.db" /var/lib/eca/database.db
fi

sudo python3 -m venv /opt/eca/.venv
sudo chown -R eca:eca /opt/eca/.venv
sudo -u eca /opt/eca/.venv/bin/pip install -r /opt/eca/backend/requirements.txt

sudo install -d -o root -g eca -m 0750 /etc/eca
sudo ECA_PUBLIC_ORIGIN="https://${DOMAIN}" python3 - <<'PY'
import grp
import os
import secrets
import tempfile
from pathlib import Path

template = Path("/opt/eca/deploy/.env.example").read_text()
settings = {
    "ECA_DB_PATH": "/var/lib/eca/database.db",
    "ALLOWED_ORIGINS": os.environ["ECA_PUBLIC_ORIGIN"],
    "ECA_ADMIN_TOKEN": secrets.token_urlsafe(48),
}
lines = []
for line in template.splitlines():
    key = line.split("=", 1)[0] if "=" in line else ""
    lines.append(f"{key}={settings[key]}" if key in settings else line)
content = "\n".join(lines) + "\n"
target = Path("/etc/eca/eca.env")
with tempfile.NamedTemporaryFile("w", dir=target.parent, delete=False) as output:
    output.write(content)
    output.flush()
    os.fchmod(output.fileno(), 0o640)
    os.fchown(output.fileno(), 0, grp.getgrnam("eca").gr_gid)
    temporary = output.name
os.replace(temporary, target)
print("Created /etc/eca/eca.env with a generated admin token; keep it private.")
PY

sudo install -o root -g root -m 0644 /opt/eca/deploy/eca-api.service /etc/systemd/system/eca-api.service
sudo systemctl daemon-reload
sudo systemctl enable --now eca-api
curl --fail http://127.0.0.1:4173/api/health

if [ "$PROXY" = caddy ]; then
  sudo apt-get install -y caddy
  if [ -f /etc/caddy/Caddyfile ]; then
    sudo cp -a /etc/caddy/Caddyfile "/etc/caddy/Caddyfile.pre-eca.$(date -u +%Y%m%d%H%M%S)"
  fi
  sed "s/eca.example.com/${DOMAIN}/g" /opt/eca/deploy/Caddyfile.eca | sudo tee /etc/caddy/Caddyfile >/dev/null
  sudo caddy validate --config /etc/caddy/Caddyfile
  sudo systemctl enable --now caddy
  sudo systemctl reload caddy
elif [ "$PROXY" = nginx ]; then
  sudo apt-get install -y nginx certbot python3-certbot-nginx
  sudo tee /etc/nginx/sites-available/eca-bootstrap >/dev/null <<EOF
server {
    listen 80;
    server_name ${DOMAIN};
    location / { return 200 "ACME bootstrap\n"; }
}
EOF
  sudo ln -sfn /etc/nginx/sites-available/eca-bootstrap /etc/nginx/sites-enabled/eca-bootstrap
  sudo nginx -t
  sudo systemctl enable --now nginx
  sudo systemctl reload nginx
  sudo certbot certonly --nginx --non-interactive --agree-tos -m "$LETSENCRYPT_EMAIL" -d "$DOMAIN"
  sed "s/eca.example.com/${DOMAIN}/g" /opt/eca/deploy/nginx-eca.conf | sudo tee /etc/nginx/sites-available/eca >/dev/null
  sudo ln -sfn /etc/nginx/sites-available/eca /etc/nginx/sites-enabled/eca
  sudo rm -f /etc/nginx/sites-enabled/eca-bootstrap
  sudo nginx -t
  sudo systemctl reload nginx
else
  printf 'Set PROXY to caddy or nginx.\n' >&2
  exit 2
fi

sudo install -d -o eca -g eca -m 0750 /var/backups/eca
sudo tee /etc/cron.d/eca-backup >/dev/null <<'EOF'
15 2 * * * eca ECA_DB_PATH=/var/lib/eca/database.db ECA_BACKUP_DIR=/var/backups/eca /opt/eca/.venv/bin/python /opt/eca/deploy/backup-sqlite.py >> /var/backups/eca/backup.log 2>&1
EOF
sudo chmod 0644 /etc/cron.d/eca-backup
```

Before running, replace `DOMAIN`, `LETSENCRYPT_EMAIL`, and optionally `PROXY`. The Caddy branch replaces the default Caddyfile after saving a timestamped copy; on a host with existing sites, merge `Caddyfile.eca` into the current configuration instead. The Nginx branch obtains the TLS certificate before installing `nginx-eca.conf`. Both proxy `/` and `/api/` to loopback port `4173`.

## Chrome Incognito Smoke Test

Open `https://DOMAIN` in Chrome Incognito and verify:

- The status badge shows **SQLite Connected**.
- **Consultant Mode** accepts the generated token from `/etc/eca/eca.env` and remains connected.
- The WhatsApp action opens a pre-filled message addressed to `923005574752`; do not send it during the check.
- **Print / Save PDF Receipt** opens print preview with **Principal Consultant: Ch Tariq** visible.

Close the Incognito window when done to discard its temporary site data and token.