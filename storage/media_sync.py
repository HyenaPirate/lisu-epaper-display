"""Only the panel worker performs transfers. Local playback stays independent."""
import hashlib
import http.client
from pathlib import Path
import os
import re
import shutil
import tempfile
import time
from urllib.parse import urlsplit
from config import PROJECT_ROOT
from settings import settings
from .media_store import Store, LIMIT, references
from .file_manager import FileManager

# Set this locally if Home Assistant and the broker use different hosts.
HA_URL = os.getenv("EPAPER_HA_URL", "")
DATA = PROJECT_ROOT / "storage" / "data"
STORE = Store(PROJECT_ROOT / "storage" / "assets")
MANIFEST = DATA / "file_manifest.json"


def download(token, size, sha, dest):
    if (not re.fullmatch("[a-f0-9]{64}", token) or type(size) is not int
            or not 0 < size <= LIMIT or not re.fullmatch("[a-f0-9]{64}", sha)):
        raise ValueError("Bad transfer metadata or file exceeds 64 MiB")
    url = urlsplit(HA_URL or f'http://{settings.get("mqtt_broker")}:8123')
    cls = {"http": http.client.HTTPConnection, "https": http.client.HTTPSConnection}[url.scheme]
    conn = cls(url.hostname, url.port, timeout=15)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(dest.parent).free < size + 16 * 1024**2:
        raise ValueError("Insufficient Pi storage")
    tmp = None
    try:
        conn.request("GET", "/api/epaper_display/media", headers={"X-Epaper-Ticket": token})
        reply = conn.getresponse()
        if reply.status != 200 or int(reply.getheader("Content-Length", "-1")) != size:
            raise ValueError(f"HA transfer rejected or changed (HTTP {reply.status})")
        h = hashlib.sha256()
        remaining = size
        deadline = time.monotonic() + 100
        with tempfile.NamedTemporaryFile(dir=dest.parent, prefix=".sync-", delete=False) as out:
            tmp = out.name
            while remaining:
                chunk = reply.read(min(65536, remaining))
                if not chunk or time.monotonic() > deadline:
                    raise ValueError("Incomplete transfer")
                h.update(chunk)
                out.write(chunk)
                remaining -= len(chunk)
            out.flush()
            os.fsync(out.fileno())
        if h.hexdigest() != sha:
            raise ValueError("SHA-256 mismatch. Original file retained.")
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest)
    finally:
        conn.close()
        if tmp:
            Path(tmp).unlink(missing_ok=True)


def usage():
    from events import events
    dashboard = DATA / "dashboard.json"
    groups = {"Picture": {"picture_image": settings.get("picture_image")}}
    if dashboard.is_file():
        groups["Dashboard"] = FileManager.load_json(dashboard)
    for rule in events.get_rules():
        groups["Rule " + rule.name] = rule.to_dict()
    used = {}
    for label, obj in groups.items():
        for key in references(obj):
            used.setdefault(key, []).append(label)
            try:
                for slide in STORE.slides(key):
                    used.setdefault(slide, []).append(label)
            except (OSError, ValueError):
                continue
    return used


def handle(op, args):
    records = FileManager.load_json(MANIFEST) if MANIFEST.exists() else {}
    if op == "media_list":
        rows = STORE.scan()
        used = usage()
        return dict(files={k: dict(v, tracked=records.get(k)==v["sha"], used=used.get(k, []))
                           for k,v in rows.items()}, free=shutil.disk_usage(STORE.root).free,
                    required=list(used))
    key = args["key"]
    dest = STORE.path(key)
    info = STORE.info(key)
    if op == "media_stat":
        return dict(info=info, tracked=bool(info and records.get(key)==info["sha"]),
                    slides=STORE.slides(key) if info and args.get("slides") else [])
    if (info or {}).get("sha") != args.get("previous"):
        raise ValueError("Local copy changed. Refresh files.")
    if op == "media_remove":
        if key in usage():
            raise ValueError("File in use on Pi")
        dest.unlink()
        records.pop(key, None)
    elif op == "media_pull":
        if not info or info["sha"] != args["sha"]:
            download(args["ticket"], args["size"], args["sha"], dest)
        records[key] = args["sha"]
    else:
        raise ValueError("Unknown media operation")
    FileManager.save_json(MANIFEST, records)
    return True
