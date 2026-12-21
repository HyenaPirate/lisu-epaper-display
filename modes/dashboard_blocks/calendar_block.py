"""Month view using the same options and fonts as Calendar mode."""
from datetime import date

from settings import settings
from ..calendar_renderer import render_calendar
from ..page_settings import WEEKDAYS
from .block import Block


class CalendarBlock(Block):
    def __init__(self, config):
        super().__init__(config)
        self.start = config.get("first_day", "Default")
        self.opacity = config.get("adjacent_opacity", -1)
        if self.start not in ("Default", *WEEKDAYS):
            raise ValueError("Invalid first weekday")
        if type(self.opacity) is not int or not -1 <= self.opacity <= 100:
            raise ValueError("Expected -1 (inherit) or 0–100 percent")

    def render(self, width, height):
        today = date.today()
        if width < 140 or height < 112:
            page, draw, box = self.create_image(width, height)
            top, bottom = self.split_vertical(box, .35)
            self.draw_text(draw, today.strftime("%b %Y"), top, bold=True, max_size=25)
            self.draw_text(draw, today.strftime("%a %d"), bottom, bold=True, max_size=50)
            return page
        prefs = settings.get_all()
        start = self.start if self.start != "Default" else prefs.get("calendar_first_day","Sunday")
        opacity = self.opacity if self.opacity != -1 else prefs.get("calendar_adjacent_opacity",0)
        page = render_calendar(today, (width,height), first_day=start, adjacent_opacity=opacity)
        if self.config.get("border", True):
            from PIL import ImageDraw
            ImageDraw.Draw(page).rectangle((0,0,width-1,height-1), outline=0)
        return page
