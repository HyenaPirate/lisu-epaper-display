"""Allowlist application code. Exclude all runtime data and local files."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile


def build(root, out, version, private):
    out.mkdir(exist_ok=True)
    artifact = out/"pi.zip"
    paths = [root/name for name in ("config.py","main.py","settings.py","VERSION")]
    for folder in ("communication","storage","modes","events","media","updater"):
        paths.extend(sorted(p for p in (root/folder).rglob("*.py")
                      if not {"__pycache__","assets","data"}.intersection(p.relative_to(root).parts)))
    with zipfile.ZipFile(artifact,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for path in paths:
            if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
                raise ValueError(f"Unexpected symlink {path}")
            z.write(path,path.relative_to(root).as_posix())
    metadata = dict(application="lisu-epaper-display",version=version,protocol=1,
                    sha256=hashlib.sha256(artifact.read_bytes()).hexdigest())
    meta,sig = out/"release.json",out/"release.sig"
    meta.write_text(json.dumps(metadata,sort_keys=True)+"\n")
    with tempfile.TemporaryDirectory() as tmp:
        key = Path(tmp)/"private.pem"
        key.write_bytes(private)
        subprocess.run(["openssl","pkeyutl","-sign","-inkey",str(key),"-rawin",
                        "-in",str(meta),"-out",str(sig)],check=True)
    subprocess.run(["openssl","pkeyutl","-verify","-pubin","-inkey",str(root/"release.pub"),
                    "-rawin","-in",str(meta),"-sigfile",str(sig)],check=True)
