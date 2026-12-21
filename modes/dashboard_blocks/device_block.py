import math

from .block import Block


class DeviceBlock(Block):
    """Render a normalized value or state from any data source."""

    def __init__(self, config: dict):
        super().__init__(config)
        precision = self.config.get("precision")
        if precision is not None and (type(precision) is not int or not 0 <= precision <= 6):
            raise ValueError("precision must be an integer from 0 to 6")

    def _value_text(self):
        if self.data.get("available", True) is False:
            return "Unavailable"
        value = self.data.get("value", self.data.get("state"))
        if value is None or (isinstance(value, str) and value.lower() in ("unknown", "unavailable")):
            return "Unavailable"
        if isinstance(value, bool):
            return "ON" if value else "OFF"
        if isinstance(value, float) and not math.isfinite(value):
            return "Unavailable"
        if isinstance(value, (int, float)):
            precision = self.config.get("precision")
            text = str(value) if precision is None else f"{value:.{precision}f}"
            unit = self.data.get("unit", self.config.get("unit", ""))
            return f"{text} {unit}" if unit else text
        if isinstance(value, str):
            if value.lower() in ("on", "off"):
                return value.upper()
            unit = self.data.get("unit", self.config.get("unit", ""))
            return f"{value} {unit}" if unit else value
        return "Unavailable"

    def render(self, width: int, height: int):
        image, draw, box = self.create_image(width, height)
        title = self.config.get("title", "")
        if title:
            title_box, box = self.split_vertical(box, 0.28)
            self.draw_text(draw, title, title_box, max_size=28)
        value = self._value_text()
        self.draw_text(draw, value, box, bold=value != "Unavailable",
                       max_size=28 if value == "Unavailable" else 160)
        return image
