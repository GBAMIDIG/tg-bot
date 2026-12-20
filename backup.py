"""Consistent SQLite snapshot -> ZIP, plus daily-backup-due rule."""
import os
import sqlite3
import tempfile
import zipfile
from datetime import datetime

from config import DB_PATH


def make_backup_zip(db_path=None):
    source_path = db_path or DB_PATH
    if not os.path.isfile(source_path):
        raise FileNotFoundError(f"SQLite database not found: {source_path}")

    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    tmpdir = tempfile.mkdtemp(prefix="vpnbot-backup-")
    snapshot = os.path.join(tmpdir, f"vpnbot-{stamp}.db")
    archive = os.path.join(tmpdir, f"vpnbot-backup-{stamp}.zip")

    source = sqlite3.connect(source_path, timeout=30)
    destination = sqlite3.connect(snapshot)
    try:
        source.backup(destination)
        destination.commit()
    finally:
        destination.close()
        source.close()

    try:
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zipped:
            zipped.write(snapshot, os.path.basename(snapshot))
    finally:
        if os.path.exists(snapshot):
            os.remove(snapshot)

    return archive


def backup_due(now_local, hour, last_date):
    return now_local.hour >= hour and last_date != now_local.strftime("%Y-%m-%d")
