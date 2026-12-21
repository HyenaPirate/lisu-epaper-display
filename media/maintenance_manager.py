"""Periodic maintenance for the Pi. No hardware writes outside DisplayManager."""
from datetime import datetime
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from events import events
from events.contexts.maintenance_context import MaintenanceContext as Flags
from settings import settings

log = logging.getLogger(__name__)


def uptime():
    return float(Path("/proc/uptime").read_text().split()[0])


def reboot_window(opts, elapsed, now):
    """Check uptime at the scheduled minute, even across midnight."""
    target = opts["maintenance_reboot_hour"] * 3600 + opts["maintenance_reboot_minute"] * 60
    late = (now.hour * 3600 + now.minute * 60 + now.second - target) % 86400
    required = opts["maintenance_reboot_interval"] - opts["maintenance_reboot_tolerance"]
    return late < opts["maintenance_reboot_window"] and elapsed - late >= required


def blocked():
    from communication.service_runner import disabled
    return disabled()


def can_reboot():
    """Check logind authorization without prompting or initiating a reboot."""
    result = subprocess.run(
        ["busctl", "--system", "call", "org.freedesktop.login1",
         "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "CanReboot"],
        capture_output=True, text=True, timeout=5, check=True)
    return result.stdout.strip() == 's "yes"'


class MaintenanceManager:
    def __init__(self, display, modes):
        self.display = display
        self.modes = modes
        self._service = os.environ.get("EPAPER_HEADLESS") == "1"
        self._since = time.monotonic()
        self._stop = threading.Event()
        self._operation = threading.Lock()
        self._worker = threading.Thread(target=self._run, name="Maintenance", daemon=True)
        self._listening = False
        self._reboot_error = None
        self._requested = False
        self._last = "waiting"
        self._retry_after = float(os.environ.pop("EPAPER_REBOOT_RETRY", "0"))
        self._context = Flags(self)

    def start(self):
        self._worker.start()

    def close(self):
        self._stop.set()
        if self._worker.is_alive():
            self._worker.join()

    def _run(self):
        # Poll reboot eligibility independently of the display check interval.
        last_display_check = float("-inf")
        while not self._stop.is_set():
            now = time.monotonic()
            interval = settings.get("maintenance_check_interval")
            if now - last_display_check >= interval:
                self.check()
                last_display_check = now
            elif settings.get("maintenance_reboot_enabled"):
                self._perform("schedule")
            self._stop.wait(min(15, max(0.1, interval - (time.monotonic() - last_display_check))))

    def _stable(self):
        return time.monotonic() - self._since >= 600

    def _scheduled(self, opts):
        return (opts["maintenance_enabled"] and opts["maintenance_reboot_enabled"]
                and self._stable() and not blocked()
                and reboot_window(opts, uptime(), datetime.now()))

    def status(self):
        opts = settings.get_all()
        elapsed = uptime()
        return {
            "running": self._worker.is_alive(),
            "last_result": self._last,
            "uptime_seconds": int(elapsed),
            "reboot_requested": self._requested,
            "reboot_error": self._reboot_error,
            "reboot_due": self._scheduled(opts),
            "stable_for_reboot": self._stable(),
            "scheduled_local_time": (
                f"{opts['maintenance_reboot_hour']:02d}:{opts['maintenance_reboot_minute']:02d}"),
            "reboot_blocked": blocked(),
            "settings": {k: v for k, v in opts.items() if k.startswith("maintenance_")},
            "display": self.display.get_status(),
        }

    def check(self):
        return self._perform("check")

    def refresh(self):
        return self._perform("refresh")

    def reboot(self):
        return self._perform("reboot")

    def _perform(self, command):
        if not self._operation.acquire(blocking=False):
            return "busy"
        try:
            if self._stop.is_set() or self._requested:
                return "stopping"
            self._last = self._evaluate(command, settings.get_all())
            return self._last
        except Exception as exc:
            self._last = "failed"
            log.exception("Maintenance %s failed", command)
            events.flag(Flags.FAILED, str(exc))
            return self._last
        finally:
            self._operation.release()

    def _evaluate(self, command, opts):
        if command != "refresh" and not opts["maintenance_enabled"]:
            return "disabled"
        if command == "reboot" and not opts["maintenance_reboot_enabled"]:
            return "reboot_disabled"
        if command == "schedule" and not self._scheduled(opts):
            return "outside_window"
        if command == "reboot" and (blocked() or not self._stable()):
            return "reboot_guard"
        state = self.modes.get_status()
        if state["closed"] or state["switching"] or state.get("temporary"):
            return "mode_busy"
        if (command != "refresh" and opts["maintenance_reboot_enabled"]
                and (command == "reboot" or self._scheduled(opts))
                and (command == "reboot" or time.monotonic() >= self._retry_after)):
            result = self._request_reboot(command)
            if result == "reboot_requested" or command == "reboot":
                return result
            # A denied automatic reboot must not prevent display maintenance.
        if command == "schedule":
            return "waiting"
        result = self.display.maintenance_refresh(
            opts["maintenance_partial_inactivity"],
            opts["maintenance_full_refresh_interval"],
            manual=command == "refresh",
            on_start=lambda reason: events.flag(Flags.STARTED, reason))
        if result in ("manual", "partial_idle", "full_interval"):
            events.flag(Flags.COMPLETED, result)
            log.info("Maintenance full refresh: %s", result)
        return result

    def _request_reboot(self, command):
        if not self._listening:
            return "starting"
        self._retry_after = time.monotonic() + 3600
        try:
            if not can_reboot():
                raise PermissionError("logind did not authorize unattended reboot")
        except (OSError, subprocess.SubprocessError) as exc:
            self._reboot_error = str(exc)
            log.error("Reboot unavailable: %s", exc)
            events.flag(Flags.FAILED, str(exc))
            return "reboot_unavailable"
        if self._stop.is_set() or not self._listening:
            return "stopping"
        if not (settings.get("maintenance_enabled") and settings.get("maintenance_reboot_enabled")):
            return "disabled"
        if blocked() or (command != "reboot" and not self._scheduled(settings.get_all())):
            return "reboot_guard"
        self._reboot_error = None
        self._requested = True
        events.flag(Flags.REBOOT_REQUESTED, command)
        log.warning("Pi reboot requested. Closing application resources.")
        # Interrupt blocking console input in main, which owns both ExitStacks.
        if self._service:
            self._stop.set()
        else:
            os.kill(os.getpid(), signal.SIGINT)
        return "reboot_requested"

    def run_console(self, keyboard):
        self._listening = True
        try:
            self.start()
            if not self._service:
                keyboard.run()
                return
            mode = settings.get("startup_mode")
            if not self.modes.set_mode(mode):
                raise RuntimeError(f"Startup mode rejected: {mode}")
            log.info("Headless service started with %s", mode)
            deadline = time.monotonic() + 300
            ready = False
            while not self._stop.wait(1):
                if blocked():
                    log.warning("Safe-mode marker detected. Stopping display.")
                    return
                if not self._worker.is_alive():
                    raise RuntimeError("Maintenance thread stopped unexpectedly")
                if not ready:
                    state = self.modes.get_status()
                    if state["current_mode"] and not state["switching"]:
                        ready = True
                        if os.getenv("EPAPER_MANAGED") == "1":
                            from updater.core import WORK
                            (WORK/"healthy").touch()
                    elif not state["requested_mode"] or time.monotonic() >= deadline:
                        raise RuntimeError(f"Startup mode failed: {mode}")
        finally:
            self._listening = False
            self.close()

    def finish_reboot(self):
        """Called only after both ExitStacks have unwound successfully."""
        if not self._requested or blocked():
            return
        try:
            subprocess.run(["systemctl", "--no-ask-password", "--no-block", "reboot"],
                           timeout=10, check=True)
        except (OSError, subprocess.SubprocessError):
            log.exception("Reboot failed after shutdown. Restarting display application.")
            os.environ["EPAPER_REBOOT_RETRY"] = str(time.monotonic() + 3600)
            os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])
