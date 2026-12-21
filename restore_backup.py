"""Restore an encrypted G-VPN full backup.

Usage:
    BOT_TOKEN=<original token> python restore_backup.py backup.zip.enc
"""
import base64
import hashlib
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python restore_backup.py <backup.zip.enc>")
    token = os.getenv("BOT_TOKEN", "")
    if not token:
        raise SystemExit("Set BOT_TOKEN to the token used when the backup was created.")

    raw = hashlib.sha256(("G-VPN full backup v1:" + token).encode()).digest()
    fernet = Fernet(base64.urlsafe_b64encode(raw))
    encrypted = Path(sys.argv[1]).read_bytes()
    try:
        payload = fernet.decrypt(encrypted)
    except InvalidToken:
        raise SystemExit("Cannot decrypt backup: BOT_TOKEN does not match the backup.")

    with tempfile.TemporaryDirectory(prefix="gvpn-restore-") as temp:
        archive_path = Path(temp) / "backup.zip"
        archive_path.write_bytes(payload)
        with zipfile.ZipFile(archive_path) as archive:
            root = Path(temp) / "unpacked"
            for member in archive.infolist():
                target = (root / member.filename).resolve()
                if root.resolve() not in target.parents and target != root.resolve():
                    raise SystemExit("Unsafe path in backup archive.")
            archive.extractall(root)

        app = root / "app"
        runtime = root / "runtime"
        destination = Path.cwd()
        if app.exists():
            for source in app.rglob("*"):
                if source.is_file():
                    relative = source.relative_to(app)
                    target = destination / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)

        db = runtime / "vpnbot.db"
        if db.exists():
            shutil.copy2(db, destination / "vpnbot.db")
        key = runtime / "secret.key"
        if key.exists():
            shutil.copy2(key, destination / "secret.key")
        for session in runtime.glob("*.session"):
            shutil.copy2(session, destination / session.name)

        env_file = runtime / "environment.json"
        if env_file.exists():
            values = json.loads(env_file.read_text(encoding="utf-8"))
            lines = []
            for name, value in values.items():
                if name and name.replace("_", "").isalnum():
                    lines.append(f"{name}={json.dumps(str(value), ensure_ascii=False)}")
            (destination / ".env").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("Restore completed. Review .env and start the bot.")


if __name__ == "__main__":
    main()
