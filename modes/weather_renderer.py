"""One-bit forecast renderer. No network or hardware dependencies."""

from datetime import datetime
from .page_settings import FOOTER
from functools import lru_cache
import math
from PIL import Image, ImageDraw, ImageFont


@lru_cache(maxsize=32)
def font(size, bold):
    return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size)


def condition(code, day):
    if code == 0:
        return "Sunny" if day else "Clear"
    if code in (1, 2):
        return "Partly cloudy"
    if code == 3:
        return "Overcast"
    if code in (45, 48):
        return "Fog"
    if 51 <= code <= 57:
        return "Drizzle"
    if 61 <= code <= 67:
        return "Rain"
    if 71 <= code <= 77 or code in (85, 86):
        return "Snow"
    if 80 <= code <= 82:
        return "Showers"
    if code >= 95:
        return "Thunderstorm"
    return "Unknown"


def icon(draw, x, y, size, item):
    if not item:
        return
    kind = condition(item["code"], item["day"])

    def point(u, v):
        return round(x + (u - 50) * size / 100), round(y + (v - 50) * size / 100)

    def box(a, b, c, d):
        return (*point(a, b), *point(c, d))

    def line(points, w=5):
        draw.line(
            [point(*p) for p in points], fill=0, width=max(2, round(size * w / 100))
        )

    def sun(cx, cy, r):
        draw.ellipse(box(cx - r, cy - r, cx + r, cy + r), fill=0)
        for k in range(8):
            a = k * math.pi / 4
            line(
                [
                    (cx + math.cos(a) * r * t, cy + math.sin(a) * r * t)
                    for t in (1.28, 1.86)
                ],
                6,
            )

    def moon(cx, cy, r):
        draw.ellipse(box(cx - r, cy - r, cx + r, cy + r), fill=0)
        draw.ellipse(
            box(cx - r * 0.53, cy - r * 1.35, cx + r * 1.16, cy + r * 0.34), fill=255
        )

    if kind == "Sunny":
        sun(50, 50, 24)
        return
    if kind == "Clear":
        moon(50, 50, 37)
        return
    if kind == "Fog":
        for i in range(4):
            line([(8 + (i % 2) * 13, 26 + i * 16), (78 + (i % 2) * 13, 26 + i * 16)], 7)
        return
    if kind == "Partly cloudy":
        if item["day"]:
            sun(67, 31, 16)
        else:
            moon(68, 32, 25)
    top = 36 if kind == "Partly cloudy" else 21 if kind == "Overcast" else 8
    for cx, cy, r in [(27, top + 32, 18), (48, top + 23, 23), (73, top + 31, 19)]:
        draw.ellipse(box(cx - r, cy - r, cx + r, cy + r), fill=0)
    draw.rectangle(box(27, top + 30, 73, top + 50), fill=0)
    if kind in ("Rain", "Showers", "Drizzle"):
        for i in range(3):
            u = 30 + 22 * i
            line([(u, 67), (u - 8, 84 if kind == "Drizzle" else 93)], 6)
    if kind == "Snow":
        for u in (25, 50, 75):
            for a in (0, math.pi / 3, -math.pi / 3):
                line(
                    [(u + t * math.cos(a), 79 + t * math.sin(a)) for t in (-10, 10)], 3
                )
    if kind == "Thunderstorm":
        draw.polygon(
            [
                point(*p)
                for p in [
                    (47, 58),
                    (34, 80),
                    (49, 80),
                    (44, 99),
                    (70, 70),
                    (55, 70),
                    (65, 58),
                ]
            ],
            fill=0,
        )


def render_weather(
    times, rows, size=(800, 480), *, show_footer=True, footer_text=FOOTER
):
    w, h = size
    if not 0 <= len(rows) <= 4 or w < 360 or h < 90 * len(rows):
        raise ValueError("Insufficient room for weather rows")
    page = Image.new("1", size, 255)
    pen = ImageDraw.Draw(page)

    def text(x, y, value, px, width, bold=False, left=False, ink=0):
        face = font(max(8, round(px)), bold)
        if face.getlength(value) > width:
            face = font(max(8, int(px * width / face.getlength(value))), bold)
        if face.getlength(value) > width:
            while value and face.getlength(value + "…") > width:
                value = value[:-1]
            value += "…"
        a, b, c, d = pen.textbbox((0, 0), value, font=face)
        pen.text(
            (round(x - (a if left else (a + c) / 2)), round(y - (b + d) / 2)),
            value,
            font=face,
            fill=ink,
        )

    def degrees(data):
        return f"{round(data['temp'])}°" if data else "–"

    def stamp(data, state):
        if not data:
            return state
        dt = datetime.fromtimestamp(data["time"])
        return (state + " " if state else "AS OF ") + dt.strftime("%H:%M")

    def forecast(x, y, width, height, item):
        if item is None:
            text(x, y + height * 0.5, "–", 24, width)
            return
        s = min(width * 0.74, height * 0.40)
        icon(pen, x, y + height * 0.27, s, item)
        text(
            x,
            y + height * 0.62,
            degrees(item),
            min(width * 0.34, height * 0.25),
            width * 0.91,
            True,
        )
        probability = item.get("rain")
        if probability is not None:
            text(
                x,
                y + height * 0.86,
                f"{round(probability)}%",
                min(width * 0.21, height * 0.16),
                width,
            )

    if not rows:
        text(w / 2, h * 0.45, "Weather configuration", 32, w * 0.9, True)
        text(w / 2, h * 0.57, "Check weather_cities or weather.json", 22, w * 0.9)
        return page
    foot = round(h * 0.067) if show_footer else 0
    bottom = h - foot
    single = len(rows) == 1
    head = round(h * (0.10 if single else 0.112))
    offset = round(h * 0.40) if single else 0
    start = 0 if single else round(w * 0.29)
    if not 1 <= len(times) <= 8:
        raise ValueError("Expected 1 to 8 forecast times")
    cell = (w - start) / len(times)
    pen.rectangle((0, offset, w - 1, offset + head - 1), fill=0)
    if not single:
        text(12, head / 2, "NOW", head * 0.43, start * 0.34 - 8, True, True, 255)
    for i, dt in enumerate(times):
        text(
            start + cell * (i + 0.5),
            offset + head / 2,
            dt.strftime("%H:%M"),
            head * 0.42,
            cell * 0.86,
            True,
            ink=255,
        )
    rh = (bottom - offset - head) / len(rows)
    for j, (city, cur, points, state) in enumerate(rows):
        y = round(offset + head + j * rh)
        if j:
            pen.line((0, y, w - 1, y), fill=0, width=2)
        label = condition(cur["code"], cur["day"]) if cur else ""
        if single:
            text(w * 0.035, offset * 0.28, city, offset * 0.24, w * 0.45, True, True)
            text(w * 0.035, offset * 0.58, label, offset * 0.16, w * 0.45, left=True)
            text(
                w * 0.035,
                offset * 0.83,
                stamp(cur, state),
                offset * 0.105,
                w * 0.45,
                True,
                True,
            )
            icon(pen, w * 0.585, offset * 0.5, min(offset * 0.81, w * 0.19), cur)
            text(w * 0.84, offset * 0.50, degrees(cur), offset * 0.60, w * 0.29, True)
        else:
            text(14, y + rh * 0.16, city, min(29, rh * 0.22), start - 26, True, True)
            icon(pen, start * 0.246, y + rh * 0.525, min(start * 0.40, rh * 0.46), cur)
            text(
                start * 0.70,
                y + rh * 0.525,
                degrees(cur),
                min(start * 0.287, rh * 0.40),
                start * 0.52,
                True,
            )
            text(
                14,
                y + rh * 0.865,
                stamp(cur, state),
                min(17, rh * 0.14),
                start - 22,
                True,
                True,
            )
            pen.line((start, y, start, round(y + rh) - 1), fill=0, width=2)
        for i, item in enumerate(points[: len(times)]):
            forecast(start + cell * (i + 0.5), y, cell, rh, item)
    if not show_footer:
        if single:
            text(w * 0.84, offset * 0.91, "Open-Meteo.com", h * 0.03, w * 0.28)
        else:
            text(
                start * 0.68,
                head / 2,
                "Open-Meteo.com",
                head * 0.26,
                start * 0.57,
                ink=255,
            )
        return page
    pen.line((0, bottom, w - 1, bottom), fill=0)
    text(
        12,
        bottom + foot / 2,
        " ".join(footer_text.split())[:180] if footer_text != FOOTER else FOOTER,
        foot * 0.44,
        w * 0.62,
        True,
        True,
    )
    text(w * 0.835, bottom + foot / 2, "Open-Meteo.com", foot * 0.46, w * 0.292)
    return page
