from datetime import datetime

from .block import Block


class ClockBlock(Block):
    """Display local time; no incoming data required."""

    def __init__(self, config: dict):
        super().__init__(config)
        if self.config.get("format", "24h") not in ("24h", "12h"):
            raise ValueError("Clock format must be '24h' or '12h'")
        if type(self.config.get("show_date", True)) is not bool:
            raise ValueError("show_date must be a boolean")

    def render(self, width: int, height: int):
        image, draw, box = self.create_image(width, height)
        now = datetime.now()
        time_format = "%H:%M" if self.config.get("format", "24h") == "24h" else "%I:%M %p"
        time_text = now.strftime(time_format)
        if self.config.get("show_date", True):
            time_box, date_box = self.split_vertical(box, 0.72)
            self.draw_text(draw, now.strftime("%d.%m.%Y"), date_box, max_size=32)
        else:
            time_box = box
        self.draw_text(draw, time_text, time_box, bold=True)
        return image
