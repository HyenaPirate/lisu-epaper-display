"""One worker for local, scheduled and HA-requested updates."""
from datetime import datetime
import logging
import os
import threading
import time
from events import events, Action
from events.state import State
from settings import settings
from .core import HOME, WORK, PROTOCOL, installed, latest, stage, state, version, write, read

LOG = logging.getLogger(__name__)


class UpdateManager:
    STATUS = State("software_update", dict, "Pi release and installation status")

    def __init__(self):
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.managed = os.getenv("EPAPER_MANAGED") == "1"
        self.current = os.getenv("EPAPER_VERSION") or installed("base")
        self.info = {"installed_version": self.current, "latest_version":self.current,
                     "protocol":PROTOCOL, "status":"idle", "error":""}
        self.next_check = 0
        self.last_day = None
        events.register_context(type(self))
        for name, fn, msg, remote in (
            ("update_status", self.status, "Pi release information", False),
            ("update_check", self.check, "Check GitHub for a stable release", True),
            ("update_install", self.install, "Install the latest signed Pi release", True),
            ("update_rollback", self.revert, "Return to the previous working application", False)):
            events.register_action(Action(name, fn, ("target",) if name=="update_install" else (),
                                          description=msg, remote_access=remote))

    def publish(self, status, **changes):
        self.info = {**self.info, **changes, "status":status}
        events.update_state(self.STATUS, self.info.copy())
        if self.managed:
            write("status.json", self.info)

    def start(self):
        s = state()
        self.publish("testing" if s["trial"] else "idle", error=s.get("error",""))
        threading.Thread(target=self.schedule, daemon=True, name="UpdateSchedule").start()

    def status(self):
        return self.info.copy()

    def check(self):
        return self.queue("check")

    def install(self, target: str = ""):
        if target:
            version(target)
        return self.queue("install",target)

    def revert(self):
        return self.queue("rollback")

    def queue(self, action, target=""):
        if self.stop.is_set() or not self.lock.acquire(False):
            return False
        try:
            if (action!="check" and not self.managed) or state()["trial"] or self.info["status"]=="restarting":
                raise ValueError("Requires a healthy supervised service")
            threading.Thread(target=self.run, args=(action,target), daemon=True, name="PiUpdate").start()
        except BaseException:
            self.lock.release()
            raise
        return True

    def run(self, action, target):
        try:
            s = state()
            if action=="rollback":
                if not s.get("previous"):
                    raise ValueError("No previous installation")
                installed(s["previous"])
                dest="rollback"
            else:
                self.next_check = time.monotonic()+settings.get("update_check_interval")
                self.publish("checking",error="")
                release = latest()
                dest = release["latest_version"]
                if version(dest)<=version(self.current):
                    self.publish("idle",latest_version=self.current)
                    return
                if dest in s["blocked"]:
                    self.publish("blocked",latest_version=self.current,
                                 error=f"Skipped rolled-back release {dest}")
                    return
                self.publish("available",**release)
                if action=="check":
                    return
                if target and target!=dest:
                    raise ValueError("Latest version changed. Check again.")
                stage(dest,self.publish)
            if not self.stop.is_set():
                self.publish("restarting")
                if not self.stop.wait(2):
                    write("switch.json",{"target":dest})
        except Exception as exc:
            LOG.exception("Pi update failed")
            self.publish("failed",error=str(exc)[:300])
        finally:
            self.lock.release()

    def schedule(self):
        while not self.stop.wait(3):
            try:
                if self.info["status"]=="testing":
                    if not state()["trial"]:
                        self.publish("idle")
                    continue
                request = WORK/"command.json"
                if self.managed and request.is_file() and not self.lock.locked():
                    command = read("command.json")
                    request.unlink(missing_ok=True)
                    if abs(command["time"]-time.time())<90:
                        {"check":self.check,"install":self.install,"rollback":self.revert}[command["action"]]()
                    continue
                opts = settings.get_all()
                policy = opts["update_policy"]
                now = datetime.now()
                if policy=="automatic" and self.managed and self.last_day!=now.date() and (
                    now.hour,now.minute)==(opts["update_install_hour"],opts["update_install_minute"]):
                    if self.install():
                        self.last_day = now.date()
                elif policy!="manual" and time.monotonic()>=self.next_check:
                    self.check()
            except Exception:
                LOG.exception("Update scheduler error")
