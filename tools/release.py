"""Build a versioned child of the source commit. Leave main untouched."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

root = Path(__file__).resolve().parents[1]
os.chdir(root)
out = root/"dist"
out.mkdir(exist_ok=True)
ha = root/"custom_components"/"epaper_display"
dry = sys.argv[1:] == ["--dry-run"]


def git(*args):
    return subprocess.check_output(["git",*args],text=True).strip()


def parse(s):
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,7})(?:\.(?:0|[1-9][0-9]{0,7})){2}",s):
        raise ValueError("VERSION must be major.minor.patch")
    return tuple(map(int,s.split(".")))


def build(v):
    (root/"VERSION").write_text(v+"\n")
    if ha.exists():
        manifest = ha/"manifest.json"
        info = json.loads(manifest.read_text())
        old = info["version"]
        info["version"]=v
        manifest.write_text(json.dumps(info,indent=2)+"\n")
        for p in [ha/"panel.py",*(ha/"frontend").glob("*.js")]:
            p.write_text(p.read_text().replace("?v="+old,"?v="+v))
        with zipfile.ZipFile(out/"epaper_display.zip","w",compression=zipfile.ZIP_DEFLATED) as z:
            for p in sorted(ha.rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts and p.suffix in (
                        ".md",".py",".json",".js",".css",".yaml",".png"):
                    z.write(p,p.relative_to(ha).as_posix())
    else:
        from package_pi import build as package
        package(root,out,v,os.environ.pop("PI_RELEASE_KEY").encode())
    files=sorted(p for p in out.iterdir() if p.name in (
        ["epaper_display.zip"] if ha.exists() else ["pi.zip","release.json","release.sig"]))
    sums=out/"SHA256SUMS"
    sums.write_text("".join(hashlib.sha256(p.read_bytes()).hexdigest()+"  "+p.name+"\n" for p in files))
    return files+[sums]


def run():
    if not dry and (os.getenv("GITHUB_REF")!="refs/heads/main" or os.getenv("GITHUB_ACTIONS")!="true"):
        raise SystemExit("Use --dry-run in a disposable checkout")
    head=git("rev-parse","HEAD")
    if not dry and git("ls-remote","origin","refs/heads/main").split()[0]!=head:
        print("Superseded by another main push")
        return
    tags=[t for t in git("tag","--list","v*").splitlines() if re.fullmatch(r"v\d+\.\d+\.\d+",t)]
    floor=parse((root/"VERSION").read_text().strip())
    last=max((parse(t[1:]) for t in tags),default=None)
    nextver=floor if not last or last<floor else (*last[:2],last[2]+1)
    existing=None
    for t in tags:
        if git("log","-1","--format=%s",t)=="Release "+t+" from "+head:
            existing=t
            break
    tag=existing or "v"+".".join(map(str,nextver))
    if existing:
        if not dry and subprocess.run(["gh","release","view",tag],stdout=subprocess.DEVNULL).returncode==0:
            print("Already released",tag)
            return
        git("checkout","--detach",tag)
    files=build(tag[1:])
    if not existing:
        git("add","VERSION",*(["custom_components"] if ha.exists() else []))
        commit=git("commit-tree",git("write-tree"),"-p",head,"-m","Release "+tag+" from "+head)
        git("tag",tag,commit)
        if not dry:
            git("push","origin","refs/tags/"+tag)
    print(tag,files)
    if not dry:
        subprocess.run(["gh","release","create",tag,"--verify-tag","--title",tag,
                        "--generate-notes",*map(str,files)],check=True)


if __name__=="__main__":
    run()
