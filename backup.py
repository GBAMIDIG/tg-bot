"""Encrypted, complete bot backup and daily scheduling rule."""
import base64
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from cryptography.fernet import Fernet

from config import BASE_DIR, BOT_TOKEN, DB_PATH


def _archive_fernet():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is required to encrypt backups")
    raw = hashlib.sha256(("G-VPN full backup v1:" + BOT_TOKEN).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(raw))


def make_backup_zip(db_path=None):
    """Return an encrypted archive containing code, DB, key, sessions and env."""
    source_db = db_path or DB_PATH
    if not os.path.isfile(source_db):
        raise FileNotFoundError("SQLite database not found")

    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    tmpdir = tempfile.mkdtemp(prefix="gvpn-backup-")
    plain_zip = os.path.join(tmpdir, f"gvpn-full-{stamp}.zip")
    encrypted = os.path.join(tmpdir, f"gvpn-full-{stamp}.zip.enc")
    snapshot = os.path.join(tmpdir, "vpnbot.db")

    try:
        source = sqlite3.connect(source_db, timeout=30)
        target = sqlite3.connect(snapshot)
        try:
            source.backup(target)
            target.commit()
        finally:
            target.close()
            source.close()

        with zipfile.ZipFile(plain_zip, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(snapshot, "runtime/vpnbot.db")
            archive.writestr(
                "runtime/environment.json",
                json.dumps(dict(os.environ), ensure_ascii=False, indent=2),
            )

            excluded_dirs = {".git", ".venv", "venv", "__pycache__", ".pytest_cache"}
            for root, dirs, files in os.walk(BASE_DIR):
                dirs[:] = [d for d in dirs if d not in excluded_dirs]
                for filename in files:
                    path = Path(root) / filename
                    rel = path.relative_to(BASE_DIR)
                    if filename in {".env", "vpnbot.db", "vpnbot.db-wal", "vpnbot.db-shm"}:
                        continue
                    if filename.endswith((".pyc", ".log", ".session-journal")):
                        continue
                    if filename.endswith(".session") or filename == "secret.key":
                        archive.write(path, str(Path("runtime") / rel.name))
                    elif path.suffix in {".py", ".txt", ".md", ".json", ".yaml", ".yml", ".toml", ".ini", ".html", ".css", ".js", ".sql"} or filename in {"Procfile", "Dockerfile"}:
                        archive.write(path, str(Path("app") / rel))

        with open(plain_zip, "rb") as source:
            encrypted_bytes = _archive_fernet().encrypt(source.read())
        with open(encrypted, "wb") as target:
            target.write(encrypted_bytes)
        return encrypted
    except Exception:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise
    finally:
        if os.path.exists(snapshot):
            os.remove(snapshot)
        if os.path.exists(plain_zip):
            os.remove(plain_zip)


def backup_due(now_local, hour, last_date):
    return now_local.hour >= hour and last_date != now_local.strftime("%Y-%m-%d")
