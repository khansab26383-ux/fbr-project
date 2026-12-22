# Production Deployment

These templates assume the project is installed at `/opt/eca`, the service runs as `eca`, and persistent data lives in `/var/lib/eca`. Change those paths and `eca.example.com` to match the host. Keep port `4173` private and terminate HTTPS at Nginx or Caddy.

The requested snapshot was verified at `backups/eca-2026-12-21-2049`; it contains `index.html`, `app.py`, `index-tracker-backup.html`, and `database.db`.

## Configure And Start

Create the service and data directories, install the project and virtual environment under `/opt/eca`, then prepare the environment file:

```sh
sudo install -d -o eca -g eca -m 0750 /var/lib/eca
sudo install -d -o root -g eca -m 0750 /etc/eca
sudo install -o root -g eca -m 0640 deploy/.env.example /etc/eca/eca.env
sudoedit /etc/eca/eca.env
```

Set a long, unique `ECA_ADMIN_TOKEN` and the real public origin in `ALLOWED_ORIGINS`; never commit the filled environment file or put the token in HTML. Use an absolute `ECA_DB_PATH` on persistent storage. Relative database paths are resolved from the `backend/` directory. The API rejects wildcard CORS origins. `/api/health` remains unauthenticated; client routes require the configured token, entered in Consultant Mode over HTTPS.

Install `eca-api.service` as `/etc/systemd/system/eca-api.service`, then:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now eca-api
sudo systemctl status eca-api
```

Install `nginx-eca.conf` in the Nginx configuration and replace its hostname and certificate paths, or add `Caddyfile.eca` to the Caddy configuration with the hostname changed. Both send `/` and `/api/` to `127.0.0.1:4173`. Validate and reload the chosen proxy (`nginx -t` before reloading Nginx, or `caddy validate` before reloading Caddy). For separate frontend and API origins, set `ALLOWED_ORIGINS` to exact frontend origins and configure `window.ECA_API_BASE` or the `eca-api-base` meta tag in the page.

## Scheduled SQLite Backups

Install `backup-sqlite.py` somewhere root-controlled and ensure the account running it can read the database and write to the backup directory. It uses Python's SQLite online backup API, so the API does not need to stop or require the `sqlite3` CLI. Example daily cron entry (adjust the project path and backup retention/off-host copy policy):

```cron
15 2 * * * ECA_DB_PATH=/var/lib/eca/database.db ECA_BACKUP_DIR=/var/backups/eca /opt/eca/.venv/bin/python /opt/eca/deploy/backup-sqlite.py >> /var/log/eca-backup.log 2>&1
```

## Chrome Incognito Verification

After HTTPS and DNS are active, open the public URL in Chrome Incognito. Confirm the status badge reads **SQLite Connected**; switch to **Consultant Mode**, enter the configured token, and confirm the API remains connected. Click the WhatsApp action and verify the pre-filled message opens for `923005574752` without sending it. Select **Print / Save PDF Receipt** and confirm the print preview includes **Principal Consultant: Ch Tariq**. Close Incognito when finished so its temporary token and site data are discarded.
