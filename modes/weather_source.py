"""Small Open-Meteo client. Only the background worker calls the network."""

import json
import logging
import math
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from config import PROJECT_ROOT
from storage.file_manager import FileManager

log = logging.getLogger(__name__)
DATA = PROJECT_ROOT / "storage" / "data"
CONFIG = DATA / "weather.json"
CACHE = DATA / "weather_cache.json"
GEO = "https://geocoding-api.open-meteo.com/v1/search"
API = "https://api.open-meteo.com/v1/forecast"
FIELDS = "temperature_2m,weather_code,is_day"


def cities(value=""):
    try:
        if value.strip():
            names = [s.strip() for s in value.split(";") if s.strip()]
        else:
            data = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
            names = data["cities"]
        if (
            not isinstance(names, list)
            or not 1 <= len(names) <= 4
            or not all(isinstance(s, str) and 2 <= len(s.strip()) <= 100 for s in names)
        ):
            raise ValueError("Expected 1 to 4 city names")
        return [s.strip() for s in names]
    except (OSError, KeyError, TypeError, ValueError) as exc:
        log.warning("Check weather_cities or %s: %s", CONFIG, exc)
        return []


def request(endpoint, **params):
    url = endpoint + "?" + urlencode(params, safe=",")
    with urlopen(
        Request(url, headers={"User-Agent": "EpaperDisplay/1.0"}), timeout=10
    ) as res:
        return json.loads(res.read(512000))


def locate(query):
    name, sep, suffix = query.rpartition(",")
    country = suffix.strip().upper()
    extra = {}
    if sep and len(country) == 2 and country.isalpha():
        query = name.strip()
        extra["countryCode"] = country
    places = request(GEO, name=query, count=1, **extra).get("results") or []
    if not places:
        raise ValueError(f"No location found for {query}")
    p = places[0]
    label = query.split(",")[0].strip()
    log.info(
        "Weather %s resolved to %s, %s, %s",
        query,
        p["name"],
        p.get("admin1", ""),
        p.get("country_code", ""),
    )
    return {"city": label, "lat": float(p["latitude"]), "lon": float(p["longitude"])}


def observation(data, i=None):
    def field(name):
        return data[name] if i is None else data[name][i]

    temp = float(field("temperature_2m"))
    if not math.isfinite(temp) or abs(temp) > 120:
        raise ValueError("Invalid temperature")
    item = {
        "time": int(field("time")),
        "temp": temp,
        "code": int(field("weather_code")),
        "day": bool(field("is_day")),
    }
    if i is not None:
        item["rain"] = field("precipitation_probability")
    return item


def fetch(query, previous=None):
    place = previous["place"] if previous else locate(query)
    data = request(
        API,
        latitude=place["lat"],
        longitude=place["lon"],
        current=FIELDS,
        hourly=FIELDS + ",precipitation_probability",
        forecast_days=3,
        timeformat="unixtime",
    )
    now = observation(data["current"])
    hours = {}
    for i, stamp in enumerate(data["hourly"]["time"]):
        try:
            hours[str(stamp)] = observation(data["hourly"], i)
        except (ValueError, KeyError, TypeError, IndexError):
            continue
    if len(hours) < 24:
        raise ValueError("Incomplete forecast")
    return {"place": place, "current": now, "hours": hours, "fetched": time.time()}


def load_cache(names):
    try:
        raw = FileManager.load_json(CACHE)
        return {key: raw[key] for key in names if key in raw and valid(raw[key])}
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def valid(data):
    try:

        def ok(item):
            return (
                type(item["time"]) is int
                and 0 < item["time"] < 10**10
                and type(item["temp"]) in (int, float)
                and abs(item["temp"]) <= 120
                and type(item["code"]) is int
                and type(item["day"]) is bool
                and (item.get("rain") is None or 0 <= item["rain"] <= 100)
            )

        p = data["place"]
        return (
            isinstance(p["city"], str)
            and abs(p["lat"]) <= 90
            and abs(p["lon"]) <= 180
            and math.isfinite(data["fetched"])
            and ok(data["current"])
            and isinstance(data["hours"], dict)
            and all(ok(h) for h in data["hours"].values())
        )
    except (TypeError, KeyError, ValueError, OverflowError):
        return False


def slots(now, count=6):
    """Fixed local wall-clock hours. Convert each separately across DST changes."""
    if not 1 <= count <= 8:
        raise ValueError("Expected 1 to 8 forecasts")
    first = now.replace(minute=0, second=0, microsecond=0) + timedelta(
        hours=4 - now.hour % 4
    )
    return [first + timedelta(hours=4 * i) for i in range(count)]


def rows(names, cache, failures, now, count=6, interval=1800):
    times = slots(now, count)
    result = []
    for query in names:
        entry = cache.get(query)
        title = query.split(",")[0].strip()
        current, future = None, [None] * count
        if entry:
            title = entry["place"]["city"]
            age = now.timestamp() - entry["current"]["time"]
            state = (
                "CACHED"
                if query in failures or age >= max(3600, interval + 900)
                else ""
            )
            if -900 <= age < 86400:
                current = entry["current"]
                future = [
                    entry["hours"].get(str(round(t.timestamp() / 3600) * 3600))
                    for t in times
                ]
            else:
                state = "OUTDATED"
        else:
            state = "UNAVAILABLE" if query in failures else "LOADING"
        result.append((title, current, future, state))
    return times, result
