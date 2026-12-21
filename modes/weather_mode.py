"""Weather runs independently of Home Assistant and the mode manager thread."""

import logging
from datetime import datetime
import threading
import time

from storage.file_manager import FileManager
from settings import settings
from .page_settings import PAGE_SETTINGS
from .mode import Mode
from . import weather_source as source
from .weather_renderer import render_weather

log = logging.getLogger(__name__)
# Serialize cache writes if a mode is stopped and restarted during a request.
_fetch_lock = threading.Lock()


class WeatherMode(Mode):
    def __init__(self, context, *, options=None):
        self._options = options
        self._prefs = self._values()
        super().__init__(
            context=context, update_interval=self._prefs["weather_update_interval"]
        )
        self.names = source.cities(self._prefs["weather_cities"])
        self._changed = threading.Event()
        self._data = source.load_cache(self.names)
        self._failed = set()
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._drawn_slot = None

    def _values(self):
        opts = settings.get_all() if self._options is None else self._options
        return {
            key: opts.get(key, definition["default"])
            for key, definition in PAGE_SETTINGS.items()
            if key.startswith("weather_")
        }

    def _apply_changes(self):
        values = self._values()
        if values == self._prefs:
            return
        with self._condition:
            if values["weather_cities"] != self._prefs["weather_cities"]:
                self.names = source.cities(values["weather_cities"])
                self._failed.intersection_update(self.names)
                self._data = {k: v for k, v in self._data.items() if k in self.names}
            self._prefs = values
            self.update_interval = values["weather_update_interval"]
        self._changed.set()
        self.request_update()

    def render(self, now=None):
        now = now or datetime.now()
        self._drawn_slot = (now.date(), now.hour // 4)
        with self._condition:
            times, rows = source.rows(
                self.names,
                self._data,
                self._failed,
                now,
                self._prefs["weather_forecast_count"],
                self.update_interval,
            )
        return render_weather(
            times,
            rows,
            (self.WIDTH, self.HEIGHT),
            show_footer=self._prefs["weather_show_footer"],
            footer_text=self._prefs["weather_footer_text"],
        )

    def _service_work(self):
        self._apply_changes()
        now = datetime.now()
        if self._drawn_slot != (now.date(), now.hour // 4):
            self.request_update()

    def _next_service_deadline(self):
        # Clock corrections and DST transitions should not leave old column labels.
        now = datetime.now()
        remaining = 14400 - ((now.hour % 4) * 3600 + now.minute * 60 + now.second)
        return time.monotonic() + min(5, remaining)

    def run(self, stop_event):
        threading.Thread(
            target=self._refresh_loop, name="WeatherFetch", daemon=True
        ).start()
        if self.names:
            # Allow the initial request to fill the page before showing a placeholder.
            if not self._data:
                deadline = time.monotonic() + 10
                while not stop_event.is_set() and time.monotonic() < deadline:
                    if self._ready.wait(0.1):
                        break
        try:
            super().run(stop_event)
        finally:
            self._stop.set()
            self._changed.set()

    def _refresh_loop(self):
        retry_at = {}
        while not self._stop.is_set():
            try:
                self._changed.clear()
                with self._condition:
                    names = list(dict.fromkeys(self.names))
                    data = self._data.copy()
                    interval = self.update_interval
                now = time.time()
                due = []
                for name in names:
                    old = data.get(name)
                    if old and int(old["fetched"] // interval) == int(now // interval):
                        continue
                    if time.monotonic() >= retry_at.get(name, 0):
                        due.append(name)
                if due:
                    with _fetch_lock:
                        if self._stop.is_set():
                            break
                        self._download(due, retry_at)
                self._ready.set()
            except Exception:
                log.exception("Weather update failed")
                self._ready.set()
                if self._stop.wait(60):
                    break
            self._changed.wait(min(30, interval - time.time() % interval))

    def _download(self, due, retry_at):
        updates = {}

        def get(name):
            try:
                entry = source.fetch(name, self._data.get(name))
                if (
                    not source.valid(entry)
                    or abs(entry["current"]["time"] - entry["fetched"]) > 3600
                ):
                    raise ValueError("Malformed forecast")
                updates[name] = entry
            except Exception as exc:
                log.warning("Weather for %s: %s", name, exc)

        threads = [
            threading.Thread(target=get, args=(name,), daemon=True, name="WeatherCity")
            for name in due
        ]
        for worker in threads:
            worker.start()
        deadline = time.monotonic() + 24
        for worker in threads:
            while (
                worker.is_alive()
                and not self._stop.is_set()
                and time.monotonic() < deadline
            ):
                worker.join(0.2)
        # Discard late replies after the deadline, including blocked DNS lookups.
        received = updates.copy()
        if self._stop.is_set():
            return
        with self._condition:
            received = {k: v for k, v in received.items() if k in self.names}
            self._data.update(received)
            cache = self._data.copy()
            for name in due:
                if name not in self.names:
                    continue
                if name in received:
                    self._failed.discard(name)
                    retry_at.pop(name, None)
                else:
                    self._failed.add(name)
                    retry_at[name] = time.monotonic() + 300
        self.request_update()
        self._ready.set()
        if received:
            try:
                FileManager.save_json(source.CACHE, cache)
            except OSError as exc:
                log.warning("Could not save weather cache: %s", exc)
