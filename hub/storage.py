import json
import os
import sqlite3
from dataclasses import asdict

from .mail import Message
from .settings import private, user_dir


class Cache:
    def __init__(self):
        self.path = user_dir("cache") / "metadata.db"
        self.db = None

    def open(self, app_id):
        private(self.path.parent)
        if self.path.is_symlink():
            raise PermissionError
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            if os.name == "posix":
                os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        self.db = sqlite3.connect(self.path)
        with self.db as db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute(
                "CREATE TABLE IF NOT EXISTS mail(app,box,mid,folder,doc,PRIMARY KEY(box,mid))"
            )
            db.execute("DELETE FROM mail WHERE app!=?", (app_id,))
        self.app_id = app_id
        return [Message(**json.loads(row[0])) for row in db.execute("SELECT doc FROM mail")]

    def replace(self, box, folder, messages):
        if self.db:
            with self.db as db:
                db.execute("DELETE FROM mail WHERE box=? AND folder=?", (box, folder))
                db.executemany(
                    "INSERT OR REPLACE INTO mail VALUES (?,?,?,?,?)",
                    ((self.app_id, box, m.mid, m.folder, json.dumps(asdict(m))) for m in messages),
                )

    def drop(self, box):
        if self.db:
            with self.db as db:
                db.execute("DELETE FROM mail WHERE box=?", (box,))

    def close(self):
        if self.db:
            self.db.close()
            self.db = None

    def clear(self):
        self.close()
        for suffix in ("", "-journal", "-shm", "-wal"):
            self.path.with_name(self.path.name + suffix).unlink(missing_ok=True)
