"""One monochrome calendar page, independent of Pi hardware and mode state."""

from calendar import Calendar
from datetime import date

from PIL import Image, ImageDraw, ImageFont
from .page_settings import WEEKDAYS

MONTHS = (
    "JANUARY",
    "FEBRUARY",
    "MARCH",
    "APRIL",
    "MAY",
    "JUNE",
    "JULY",
    "AUGUST",
    "SEPTEMBER",
    "OCTOBER",
    "NOVEMBER",
    "DECEMBER",
)


def render_calendar(
    today: date, size=(800, 480), *, first_day="Sunday", adjacent_opacity=0
) -> Image.Image:
    start = WEEKDAYS.index(first_day)
    if not 0 <= adjacent_opacity <= 100:
        raise ValueError("Opacity must be from 0 to 100")
    width, height = size
    if width < 140 or height < 112:
        raise ValueError("Calendar needs at least 140 x 112 pixels")
    page = Image.new("1", size, 255)
    pen = ImageDraw.Draw(page)
    calendar = Calendar(start)
    weeks = calendar.monthdatescalendar(today.year, today.month)
    # Dither only the neighbouring dates, preserving the original sharp 1-bit text.
    muted = Image.new("1", size, 255)
    muted_pen = ImageDraw.Draw(muted)
    banner = round(height * 0.155)
    grid = round(height * 0.242)
    pad = round(width * 0.022)
    row = (height - grid) / len(weeks)
    column = (width - 2 * pad) / 7

    def font(px, bold=False):
        name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
        return ImageFont.truetype(name, max(6, round(px)))

    def label(text, x, y, face, color=0, left=False, target=pen):
        a, b, c, d = pen.textbbox((0, 0), text, font=face)
        target.text(
            (round(x - (a if left else (a + c) / 2)), round(y - (b + d) / 2)),
            text,
            fill=color,
            font=face,
        )

    title_size = min(banner * 0.58, width * 0.074)
    title = font(title_size, True)
    year = font(title_size)
    pen.rectangle((0, 0, width - 1, banner - 1), fill=0)
    month = MONTHS[today.month - 1]
    x = pad + round(width * 0.014)
    label(month, x, banner / 2, title, 255, left=True)
    label(
        "/ " + str(today.year),
        x + title.getlength(month) + title_size * 0.32,
        banner / 2,
        year,
        255,
        left=True,
    )
    weekday = font(min((grid - banner) * 0.44, column * 0.21), True)
    digits = font(min(row * 0.59, column * 0.43), True)
    centers = [pad + (i + 0.5) * column for i in range(7)]
    for idx, center in zip(calendar.iterweekdays(), centers):
        name = WEEKDAYS[idx][:3].upper()
        label(name, center, (banner + grid) / 2, weekday)
    for i, week in enumerate(weeks):
        top = grid + round(i * row)
        pen.line(
            (pad, top, width - pad - 1, top),
            fill=0,
            width=2 if i == 0 and height >= 320 else 1,
        )
        cy = grid + (i + 0.5) * row
        for stamp, cx in zip(week, centers):
            day = stamp.day
            if stamp.month != today.month:
                if adjacent_opacity:
                    label(str(day), cx, cy, digits, target=muted_pen)
                continue
            if day == today.day:
                dx = min(column * 0.44, row * 0.59)
                dy = row * 0.415
                pen.rounded_rectangle(
                    (round(cx - dx), round(cy - dy), round(cx + dx), round(cy + dy)),
                    radius=max(1, round(dy * 0.22)),
                    fill=0,
                )
            label(str(day), cx, cy, digits, 255 if day == today.day else 0)
    if adjacent_opacity:
        # Fixed ordered dithering keeps the dots stable between refreshes.
        from PIL import ImageChops

        mask = muted.convert("L").point(lambda x: 255 - x).getbbox()
        if mask:
            patch = muted.crop(mask)
            pixels = patch.load()
            for y in range(patch.height):
                for x in range(patch.width):
                    if not pixels[x, y]:
                        u, v = x + mask[0], y + mask[1]
                        rank = 0
                        for bit in range(4):
                            rank = (
                                (rank << 2)
                                | ((((u ^ v) >> bit) & 1) << 1)
                                | ((v >> bit) & 1)
                            )
                        if (rank + 0.5) * 100 >= adjacent_opacity * 256:
                            pixels[x, y] = 255
            muted.paste(patch, mask[:2])
            page = ImageChops.logical_and(page, muted)
    return page
