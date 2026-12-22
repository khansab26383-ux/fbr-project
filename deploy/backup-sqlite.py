#!/usr/bin/env python3
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

os.umask(0o077)
db_path = Path(os.environ.get("ECA_DB_PATH", "/var/lib/eca/database.db")).expanduser()
backup_dir = Path(os.environ.get("ECA_BACKUP_DIR", "/var/backups/eca")).expanduser()


def main():
    if not db_path.is_file():
        raise FileNotFoundError(f"Database not found: {db_path}")

    backup_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup_path = backup_dir / f"database-{timestamp}.db"
    handle, temporary_path = tempfile.mkstemp(prefix=".eca-database-", suffix=".tmp", dir=backup_dir)
    os.close(handle)

    source = None
    destination = None
    try:
        source = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
        destination = sqlite3.connect(temporary_path)
        source.backup(destination)
        integrity = destination.execute("PRAGMA integrity_check").fetchone()
        if integrity != ("ok",):
            raise RuntimeError(f"SQLite backup integrity check failed: {integrity}")
        destination.close()
        destination = None
        source.close()
        source = None
        os.replace(temporary_path, backup_path)
    except Exception:
        if destination is not None:
            destination.close()
        if source is not None:
            source.close()
        Path(temporary_path).unlink(missing_ok=True)
        raise

    print(f"Created verified SQLite backup: {backup_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"SQLite backup failed: {error}", file=sys.stderr)
        sys.exit(1)