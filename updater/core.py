"""Release staging. Only install signed application files from our own repo."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.request import Request, urlopen
import zipfile

HOME = Path(os.environ.get("EPAPER_HOME", Path(__file__).resolve().parents[1])).resolve()
WORK = HOME / ".updates"
REPO = "Hyenapirate/lisu-epaper-display"
RELEASES = "https://github.com/" + REPO + "/releases"
PROTOCOL = 1
MAX_BYTES = 16*1024*1024


def version(v):
    if not isinstance(v, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,7})(?:\.(?:0|[1-9][0-9]{0,7})){2}", v):
        raise ValueError("Expected major.minor.patch")
    return tuple(map(int, v.split(".")))


def location(slot):
    if slot == "base":
        return HOME
    version(slot)
    return WORK / "versions" / slot


def installed(slot):
    v = (location(slot)/"VERSION").read_text().strip()
    version(v)
    if slot != "base" and slot != v:
        raise ValueError("Wrong release directory")
    return v


def read(name, default=None):
    try:
        return json.loads((WORK/name).read_text())
    except FileNotFoundError:
        return default


def write(name, data):
    WORK.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=WORK, delete=False) as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, WORK/name)
    fd = os.open(WORK, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def state():
    return read("state.json", {"active":"base","previous":None,"trial":False,"blocked":[]})


def fetch(url, limit):
    with urlopen(Request(url, headers={"User-Agent":"Lisu-epaper/1"}), timeout=25) as res:
        data = res.read(limit+1)
        if not res.url.startswith("https://") or len(data)>limit:
            raise ValueError("Invalid release response")
        return data


def latest():
    raw = json.loads(fetch(f"https://api.github.com/repos/{REPO}/releases/latest", 1048576))
    v = raw["tag_name"].removeprefix("v")
    version(v)
    if raw["tag_name"] != "v"+v or raw["prerelease"] or raw["draft"]:
        raise ValueError("Not a stable release")
    return {"latest_version":v, "release_url": RELEASES+"/tag/v"+v,
            "notes":(raw.get("body") or "")[:2500]}


def stage(v, progress):
    version(v)
    key = HOME/"release.pub"
    if not key.is_file():
        raise ValueError("Missing trusted release.pub in the base installation")
    prefix = f"{RELEASES}/download/v{v}/"
    dest = location(v)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(WORK).free < MAX_BYTES*3:
        raise OSError("Need 48 MiB free for update")
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        tmp = Path(tmp)
        meta, sig = tmp/"release.json", tmp/"release.sig"
        meta.write_bytes(fetch(prefix+meta.name,4096))
        sig.write_bytes(fetch(prefix+sig.name,256))
        progress("verifying")
        subprocess.run(["openssl","pkeyutl","-verify","-pubin","-inkey",str(key),
                        "-rawin","-in",str(meta),"-sigfile",str(sig)],check=True,
                       capture_output=True,timeout=10)
        desc = json.loads(meta.read_bytes())
        if desc["version"] != v or desc["protocol"] != PROTOCOL or desc["application"]!="lisu-epaper-display":
            raise ValueError("Incompatible release")
        progress("downloading")
        data = fetch(prefix+"pi.zip", MAX_BYTES)
        if hashlib.sha256(data).hexdigest() != desc["sha256"]:
            raise ValueError("Release hash mismatch")
        progress("staging")
        out = tmp/"app"
        out.mkdir()
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            items = archive.infolist()
            if len(items)>1024 or sum(i.file_size for i in items)>MAX_BYTES:
                raise ValueError("Oversized package")
            for item in items:
                name = item.filename
                if name != "VERSION" and not re.fullmatch(r"(?:(?:communication|events|media|modes|storage|updater)/(?:\w+/)*)?\w+\.py",name):
                    raise ValueError("Unexpected package entry")
                if name.startswith(("storage/data/","storage/assets/")):
                    raise ValueError("User data in package")
                body = archive.read(item)
                if name.endswith(".py"):
                    compile(body,name,"exec")
                path = out/name
                path.parent.mkdir(parents=True,exist_ok=True)
                with path.open("xb") as f:
                    f.write(body)
            for name in ("main.py","communication/service_runner.py","config.py","updater/core.py"):
                if not (out/name).is_file():
                    raise ValueError("Incomplete application")
            if (out/"VERSION").read_text().strip()!=v:
                raise ValueError("Package version mismatch")
        if dest.exists():
            if v in (state()["active"],state()["previous"]):
                raise ValueError("Cannot replace active or backup version")
            shutil.rmtree(dest)
        out.rename(dest)


def rollback(s, reason):
    if not s.get("previous"):
        raise ValueError("No previous installation")
    installed(s["previous"])
    bad = s["active"]
    s.update(active=s["previous"], previous=s.get("older"), older=None, trial=False,
             blocked=list(dict.fromkeys(s["blocked"]+[bad]))[-32:], error=reason)
    write("state.json",s)


def activate(s, target):
    if target=="rollback":
        rollback(s,"Manual rollback")
        return
    if version(installed(target))<=version(installed(s["active"])) or target in s["blocked"]:
        raise ValueError("Downgrade or previously failed release")
    s.update(older=s["previous"],previous=s["active"],active=target,trial=True,error="")
    write("state.json",s)
