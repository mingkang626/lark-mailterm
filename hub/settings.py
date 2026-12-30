import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile

from .contacts import valid_address

APP = "lark-mail-hub-web"


def user_dir(kind, system=None):
    system = system or sys.platform
    home = Path.home()
    if system == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        return base / APP / kind
    if system == "darwin":
        return home / "Library" / ("Caches" if kind == "cache" else "Application Support") / APP
    name = os.environ.get(f"XDG_{kind.upper()}_HOME")
    if kind == "data" and not name:
        return home / ".local" / "share" / APP
    return (Path(name) if name and os.path.isabs(name) else home / ("." + kind)) / APP


def private(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or (os.name == "posix" and path.stat().st_uid != os.getuid()):
        raise PermissionError
    if os.name == "posix":
        path.chmod(0o700)
    return path


def save_text(path, text):
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        f.write(text)
    os.replace(f.name, path)


@dataclass
class Settings:
    app_id: str = ""
    interval: int = 120
    allow: list = field(default_factory=list)
    cache: bool = False
    remember: bool = False

    @classmethod
    def form(cls, obj):
        boxes = sorted(set(filter(None, re.split(r"[,，;；\s]+", obj["allow"].lower()))))
        if not all(map(valid_address, boxes)):
            raise ValueError("请检查白名单中的完整邮箱地址")
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", obj["app_id"].strip()):
            raise ValueError("请填写有效的 App ID")
        if not str(obj["interval"]).isdecimal() or not 0 <= int(obj["interval"]) <= 86400:
            raise ValueError("刷新间隔应为 0 至 86400 秒")
        return cls(
            obj["app_id"].strip(),
            int(obj["interval"]),
            boxes,
            obj["cache"],
            obj.get("remember", False),
        )

    @classmethod
    def load(cls):
        try:
            return cls(
                **json.loads((user_dir("config") / "settings.json").read_text(encoding="utf-8"))
            )
        except (ValueError, TypeError, OSError):
            return cls()

    def save(self):
        save_text(private(user_dir("config")) / "settings.json", json.dumps(asdict(self)))
