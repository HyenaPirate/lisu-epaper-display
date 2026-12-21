"""Run once from the Pi repository on your development computer."""
import os
from pathlib import Path
import subprocess
import sys

repo = sys.argv[1] if len(sys.argv)>1 else "Hyenapirate/lisu-epaper-display"
root = Path(__file__).resolve().parents[1]
key = Path.home()/".lisu-signing"/"pi-update.pem"
public = root/"release.pub"
key.parent.mkdir(mode=0o700, exist_ok=True)
if not key.exists():
    if public.exists():
        raise SystemExit("Restore your existing signing key first. Never silently rotate it.")
    data = subprocess.check_output(["openssl","genpkey","-algorithm","ED25519"])
    with os.fdopen(os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
        f.write(data)
pub = subprocess.check_output(["openssl","pkey","-in",str(key),"-pubout"])
if public.exists() and public.read_bytes().strip()!=pub.strip():
    raise SystemExit("Local key does not match release.pub")
public.write_bytes(pub)
print("Back up this PRIVATE file securely and keep it outside Git:",key)
subprocess.run(["gh","secret","set","PI_RELEASE_KEY","--repo",repo],input=key.read_bytes(),check=True)
print("GitHub Actions secret configured. Commit release.pub and keep a copy on the Pi.")
