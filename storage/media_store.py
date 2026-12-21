"""Shared on-disk media conventions. No HA or GPIO imports."""
import hashlib
import json
from pathlib import Path
import threading

LIMIT = 64 * 1024 * 1024
KINDS = {"images": {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".json"},
         "audio": {".mp3", ".wav", ".flac", ".ogg", ".aiff"}, "files": None}


def split(key):
    kind, _, name = key.partition("/")
    if (kind not in KINDS or not 1 <= len(name) <= 255 or not name.isprintable()
            or "\\" in name or ":" in name or any(not p or p.startswith(".")
            or len(p.encode()) > 255 for p in name.split("/"))
            or (KINDS[kind] and Path(name).suffix.lower() not in KINDS[kind])):
        raise ValueError(f"Invalid media path or extension: {key}")
    return kind, name


def references(data):
    result = set()
    def visit(x):
        if isinstance(x, list):
            for item in x:
                visit(item)
        elif isinstance(x, dict):
            if x.get("type") == "image" and isinstance(x.get("config"), dict):
                add("images", x["config"].get("filename"))
            add("images", x.get("picture_image"))
            args = x.get("args")
            if isinstance(args, dict):
                if x.get("name") == "audio_play_sound":
                    add("audio", args.get("filename"))
                if x.get("name") == "mode_temporary":
                    add("audio", args.get("audio"))
            for val in x.values():
                visit(val)
    def add(kind, name):
        if isinstance(name, str) and name:
            key = kind + "/" + name
            split(key)
            result.add(key)
    visit(data)
    return result


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.cache = {}
        self.lock = threading.RLock()

    def path(self, key):
        split(key)
        p = self.root
        if p.is_symlink():
            raise ValueError("Media root cannot be a symlink")
        for part in key.split("/"):
            p = p / part
            if p.is_symlink():
                raise ValueError("Media symlinks are disabled")
        return p

    def info(self, key):
        with self.lock:
            p = self.path(key)
            if not p.is_file():
                return None
            s = p.stat()
            stamp = (s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
            if self.cache.get(key, (None,))[0] != stamp:
                h = hashlib.sha256()
                with p.open("rb") as f:
                    for part in iter(lambda: f.read(131072), b""):
                        h.update(part)
                self.cache[key] = stamp, dict(size=s.st_size, sha=h.hexdigest())
            return self.cache[key][1]

    def scan(self):
        rows = {}
        for kind in KINDS:
            folder = self.root / kind
            if folder.is_symlink() or self.root.is_symlink():
                continue
            folder.mkdir(parents=True, exist_ok=True)
            for path in folder.rglob("*"):
                key = path.relative_to(self.root).as_posix()
                try:
                    info = self.info(key)
                    if info:
                        rows[key] = info
                except (FileNotFoundError, ValueError):
                    continue
        return rows

    def slides(self, key):
        if not (key.startswith("images/") and key.lower().endswith(".json")):
            return []
        p = self.path(key)
        if p.stat().st_size > 1048576:
            raise ValueError("Slideshow exceeds 1 MiB")
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        names = data.get("images") if isinstance(data, dict) else None
        if not isinstance(names, list) or not names or len(names) > 500:
            raise ValueError("Slideshow needs 1–500 images")
        keys = []
        for name in names:
            if not isinstance(name, str) or name.lower().endswith(".json"):
                raise ValueError("Expected image filenames")
            split("images/" + name)
            keys.append("images/" + name)
        return keys
