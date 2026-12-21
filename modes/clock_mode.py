from datetime import datetime

from PIL import Image, ImageDraw, ImageFont
from settings import settings
from media.media_context import MediaContext
from .mode import Mode


class ClockMode(Mode):

    def __init__(self, context: MediaContext, *, options=None):
        options = settings if options is None else options

        super().__init__(
            context=context,
            update_interval=1.0,
        )

        self._time_font = ImageFont.truetype(
            options.get("clock_time_font"),
            options.get("clock_time_size")
        )

        self._date_font = ImageFont.truetype(
            options.get("clock_date_font"),
            options.get("clock_date_size")
        )

    def render(self, now=None) -> Image.Image:

        if now is None:
            now = datetime.now()

        image = Image.new(
            "1",
            (self.WIDTH, self.HEIGHT),
            255
        )

        draw = ImageDraw.Draw(image)

        time_text = now.strftime("%H:%M")
        date_text = now.strftime("%A, %d %B %Y")

        self._draw_centered(
            draw,
            time_text,
            self._time_font,
            self.HEIGHT * 0.4,
            self.WIDTH
        )

        self._draw_centered(
            draw,
            date_text,
            self._date_font,
            self.HEIGHT * 0.7,
            self.WIDTH
        )

        return image

    @staticmethod
    def _draw_centered(draw, text, font, center_y, full_width):

        left, top, right, bottom = draw.textbbox(
            (0, 0),
            text,
            font=font
        )

        width = right - left
        height = bottom - top

        x = (full_width - width) / 2 - left
        y = center_y - height / 2 - top

        draw.text(
            (x, y),
            text,
            font=font,
            fill=0
        )