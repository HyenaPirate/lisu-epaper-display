"""One-city dashboard forecast. Network work stays off the display thread."""
import logging
import threading
import time
from datetime import datetime
from weakref import WeakMethod

from settings import settings
from storage.file_manager import FileManager
from .. import weather_source as source
from ..weather_renderer import condition, icon
from .block import Block

log = logging.getLogger(__name__)


class Forecasts:
    """Share downloads between active layouts and panel previews."""
    def __init__(self):
        self.lock = threading.RLock()
        self.path = source.DATA / "dashboard_weather.json"
        self.entries = None
        self.failures = {}
        self.pending = {}
        self.changed = threading.Condition(self.lock)
        self.running = False

    def _load(self):
        try:
            raw = FileManager.load_json(self.path)
            return {k: v for k, v in raw.items() if source.valid(v)}
        except (OSError, ValueError, AttributeError, TypeError):
            return {}

    def read(self, city, interval, notify):
        with self.lock:
            if self.entries is None:
                self.entries = self._load()
            if city not in self.entries:
                self.entries.update(source.load_cache([city]))
            entry = self.entries.get(city)
            now = time.time()
            retry = self.failures.get(city, 0)
            if (not entry or not -60 <= now-entry["fetched"] < interval) and time.monotonic() >= retry:
                if city not in self.pending and len(self.pending) < 64:
                    self.pending[city] = set()
                if city in self.pending and notify:
                    self.pending[city].add(WeakMethod(notify))
                if not self.running:
                    self.running = True
                    threading.Thread(target=self._worker, name="DashboardWeather", daemon=True).start()
            return entry, bool(retry)

    def _worker(self):
        while True:
            with self.lock:
                if not self.pending:
                    self.running = False
                    return
                city = next(iter(self.pending))
                old = self.entries.get(city)
            try:
                entry = source.fetch(city, old)
                if not source.valid(entry):
                    raise ValueError("Invalid forecast")
                with self.lock:
                    self.entries[city] = entry
                    self.failures.pop(city, None)
                    if len(self.entries) > 128:
                        del self.entries[min(self.entries, key=lambda k: self.entries[k]["fetched"])]
                    snapshot = self.entries.copy()
                try:
                    FileManager.save_json(self.path, snapshot)
                except OSError as exc:
                    log.warning("Dashboard weather cache: %s", exc)
            except Exception as exc:
                log.warning("Dashboard weather for %s: %s", city, exc)
                with self.lock:
                    self.failures[city] = time.monotonic() + 300
            with self.lock:
                callbacks = self.pending.pop(city)
                self.changed.notify_all()
            for ref in callbacks:
                cb = ref()
                if cb:
                    cb()


forecasts = Forecasts()


class WeatherBlock(Block):
    def __init__(self, config):
        super().__init__(config)
        city = config.get("city", "")
        if (not isinstance(city, str) or not city.isprintable() or ";" in city
                or len(city.strip()) == 1 or len(city) > 100):
            raise ValueError("Enter one city, optionally followed by a country code")
        self.city = city.strip()
        self.count = config.get("forecast_count", 3)
        if type(self.count) is not int or not 0 <= self.count <= 8:
            raise ValueError("Use 0–8 forecast columns")
        self.rain = config.get("show_rain", True)
        if type(self.rain) is not bool:
            raise ValueError("show_rain must be boolean")
        self.row = None

    def prepare(self, notify=None):
        opts = settings.get_all()
        interval = opts.get("weather_update_interval", 1800)
        names = [self.city] if self.city else source.cities(opts.get("weather_cities", ""))
        if not names:
            self.row = None
            return
        city = names[0]
        self.query = city
        entry, failed = forecasts.read(city, interval, notify)
        self.times, rows = source.rows([city], {city: entry}, {city} if failed else set(),
                                       datetime.now(), max(1, self.count), interval)
        self.row = rows[0]

    def render(self, width, height):
        page, draw, (x, y, right, bottom) = self.create_image(width, height)
        w, h = right-x, bottom-y
        title, current, future, state = self.row or ("Weather", None, [], "SET CITY")
        def text(value, l, t, r, b, size, bold=False):
            self.draw_text(draw, value, (int(l), int(t), int(r), int(b)),
                           bold=bold, max_size=max(1, int(size)))
        temp = f"{round(current['temp'])}°C" if current else state
        if w < 90 or h < 54:
            text(title, x, y, right, y+h*.35, 17, True)
            text(("~" if current and state else "")+temp, x, y+h*.42, right, bottom, 40, True)
            return page
        header = min(40, max(13, h//5))
        top = y+header+4
        if w >= 210 and current:
            stamp = datetime.fromtimestamp(current["time"]).strftime("%H:%M")
            label = (state or "NOW")+" "+stamp
            mid = right-min(w*.42, 155)
            text(title, x, y, mid, top-5, header*.75, True)
            text(label, mid, y, right, top-5, header*.48)
        else:
            text(title+(" · "+state if state and current else ""), x, y, right, top-5, header*.7, True)
        draw.line((x,top-2,right-1,top-2), fill=0)
        foot = 13 if h >= 110 and w >= 145 else 0
        end = bottom-foot
        if foot:
            text("Open-Meteo", x, end+2, right, bottom, 11)
        if not current:
            text(state, x, top, right, end, 23, True)
            return page
        hh = end-top
        n = min(self.count, max(0, (w-120)//48)) if hh >= 72 else 0
        area = w if not n else max(120, int(w*2/(2+n)))
        edge = x+area
        label = condition(current["code"], current["day"])
        if area >= 155 and hh >= 52:
            s = min(area*.39, hh*.85)
            icon(draw, x+area*.21, top+hh*.50, s, current)
            left = x+area*.42
        else:
            left = x
        text(temp, left, top+hh*.06, edge-3, top+hh*.66, hh*.55, True)
        text(label, left, top+hh*.72, edge-3, end-2, min(27,hh*.17))
        for i in range(n):
            l = edge+(w-area)*i//n
            r = edge+(w-area)*(i+1)//n
            draw.line((l, top+3, l, end-3), fill=0)
            item = future[i]
            rain = self.rain and hh >= 98 and item and item.get("rain") is not None
            text(self.times[i].strftime("%H:%M"), l+3, top+2, r-2, top+hh*.20, min(23,hh*.13))
            if item:
                icon(draw, (l+r)/2, top+hh*.40, min((r-l)*.72,hh*.34), item)
            text(f"{round(item['temp'])}°" if item else "–", l+2, top+hh*.60,
                 r-1, top+hh*(.82 if rain else .96), min(42,hh*.21), True)
            if rain:
                text(f"{round(item['rain'])}%", l+2, top+hh*.86, r-1, end, min(22,hh*.12))
        return page

def warm_weather(blocks, stop=None):
    """One bounded wait across all uncached cities on the first frame."""
    waiting = set()
    for block, _ in blocks:
        if isinstance(block, WeatherBlock):
            block.prepare()
            if block.row and block.row[-1] == "LOADING":
                waiting.add(block.query)
    deadline = time.monotonic() + (3 if stop is not None else 6)
    with forecasts.changed:
        while waiting.intersection(forecasts.pending):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or (stop is not None and stop.is_set()):
                return
            forecasts.changed.wait(min(.1, remaining))
