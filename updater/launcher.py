"""Base supervisor survives application changes. systemd still owns crash limits."""
import os
import signal
import shutil
import re
import subprocess
import sys
import time
from .core import HOME, WORK, activate, installed, location, read, rollback, state, write


PROBATION = 60
MAX_STARTUP = 330
RESTART_DELAY = 5


def prune(s):
    """Prune only directories created under the updater-owned versions root."""
    keep = {s.get(k) for k in ("active", "previous", "older")}
    root = WORK/"versions"
    if root.is_dir():
        for path in root.iterdir():
            if (path.name not in keep and re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+",path.name)
                    and not path.is_symlink() and (path/"VERSION").is_file()):
                shutil.rmtree(path, ignore_errors=True)


def supervise():
    from communication.service_runner import disabled
    stopping = False
    def stop(*_):
        nonlocal stopping
        stopping = True
    signal.signal(signal.SIGINT,stop)
    signal.signal(signal.SIGTERM,stop)
    WORK.mkdir(mode=0o700,exist_ok=True)
    s = state()
    if s["trial"]:
        rollback(s,"Interrupted probation")
    while not stopping and not disabled():
        s = state()
        for name in ("healthy","switch.json"):
            (WORK/name).unlink(missing_ok=True)
        env = dict(os.environ,EPAPER_HOME=str(HOME),EPAPER_MANAGED="1",
                   EPAPER_VERSION=installed(s["active"]),PYTHONDONTWRITEBYTECODE="1")
        try:
            proc = subprocess.Popen([sys.executable,"-u","-m","communication.service_runner","child"],
                                    cwd=location(s["active"]),env=env)
        except OSError:
            if not s["trial"]:
                raise
            rollback(s, "Could not launch update")
            continue
        started = time.monotonic()
        ready = None
        target = None
        while proc.poll() is None:
            now = time.monotonic()
            if stopping or disabled():
                break
            if s["trial"]:
                if (WORK/"healthy").exists():
                    ready = ready or now
                    if now-ready>=PROBATION:
                        s.update(trial=False,error="")
                        write("state.json",s)
                        prune(s)
                elif now-started>MAX_STARTUP:
                    break
            elif (WORK/"switch.json").exists():
                target = read("switch.json")["target"]
                break
            time.sleep(.5)
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(timeout=45)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        if stopping or disabled():
            return 0
        if s["trial"]:
            rollback(s, "Startup check failed for "+s["active"])
            print("Rolled back to",s["active"],flush=True)
            time.sleep(RESTART_DELAY)
            continue
        if target and proc.returncode==0:
            activate(s,target)
            time.sleep(RESTART_DELAY)
            continue
        return 1 if proc.returncode else 0
    return 0
