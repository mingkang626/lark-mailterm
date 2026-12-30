"""Optional per-user credential storage, independent of desktop services."""

import json
import os
import time
from tempfile import NamedTemporaryFile

from cryptography.fernet import Fernet, InvalidToken

from .settings import private, user_dir


def atomic_write(path, data):
    private(path.parent)
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = out.name
        out.write(data)
    try:
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


class Vault:
    def __init__(self):
        self.key = user_dir("data") / "device.key"
        self.path = user_dir("config") / "credentials.enc"

    def save(self, app_id, secret, token=None, expires=0):
        if not self.key.exists():
            atomic_write(self.key, Fernet.generate_key())
        cipher = Fernet(self.key.read_bytes())
        raw = json.dumps(dict(app_id=app_id, secret=secret, token=token, expires=expires)).encode()
        atomic_write(self.path, cipher.encrypt(raw))

    def load(self, app_id):
        try:
            raw = Fernet(self.key.read_bytes()).decrypt(self.path.read_bytes())
            data = json.loads(raw)
            if data["app_id"] != app_id or not data["secret"]:
                return None
            if data["expires"] <= time.time():
                data["token"] = None
            return data
        except (InvalidToken, OSError, ValueError, KeyError, TypeError):
            return None

    def forget(self):
        self.path.unlink(missing_ok=True)
        self.key.unlink(missing_ok=True)
