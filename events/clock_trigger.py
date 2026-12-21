"""Publish local wall-clock minutes independently of the active display mode."""
from datetime import datetime
from threading import Event, Thread

from events import events
from events.flag import Flag


class ClockTrigger:
    MINUTE = Flag("clock_minute", str, "Local time in 24-hour HH:MM format")

    def __init__(self):
        events.register_context(type(self))
        self._stop = Event()
        self._thread = Thread(target=self._run, name="ClockTrigger", daemon=True)
        self._seen = {}

    def start(self):
        self._thread.start()

    def close(self):
        self._stop.set()
        self._thread.join()

    def tick(self, now):
        day = now.date()
        if day not in self._seen:
            if len(self._seen) >= 2:
                del self._seen[next(iter(self._seen))]
            self._seen[day] = set()
        minute = now.strftime("%H:%M")
        if minute not in self._seen[day]:
            self._seen[day].add(minute)
            events.flag(self.MINUTE, minute)

    def _run(self):
        while not self._stop.is_set():
            now = datetime.now()
            self.tick(now)
            self._stop.wait(min(10.0, 60 - now.second - now.microsecond / 1e6))
