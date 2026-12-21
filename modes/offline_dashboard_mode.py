from datetime import datetime

from PIL import Image, ImageDraw, ImageFont

from media.media_context import MediaContext
from .mode import Mode
from settings import settings




class OfflineDashboardMode(Mode):

    def __init__(self, context: MediaContext, *, options=None):
        options = settings if options is None else options

        DASHBOARD_UPDATE_INTERVAL = options.get("dashboard_refresh_interval")

        super().__init__(
            context=context,
            update_interval=DASHBOARD_UPDATE_INTERVAL,
        )

        font_path = options.get("dashboard_text_font")

        self._title_font = ImageFont.truetype(font_path, options.get("dashboard_title_size"))
        self._label_font = ImageFont.truetype(font_path, options.get("dashboard_label_size"))
        self._value_font = ImageFont.truetype(font_path, options.get("dashboard_value_size"))

    def render(self) -> Image.Image:

        data = self.context.sensors.read_all()

        environment = data.get("environment") or {}
        system = data.get("system") or {}

        values = [
            (
                "Temperature",
                self._format_value(
                    environment.get("temperature_c"), "°C"
                )
            ),
            (
                "Humidity",
                self._format_value(
                    environment.get("humidity_percent"), "%"
                )
            ),
            (
                "Pressure",
                self._format_value(
                    environment.get("pressure_hpa"), "hPa"
                )
            ),
            (
                "CPU Usage",
                self._format_value(
                    system.get("cpu_usage_percent"), "%"
                )
            ),
            (
                "CPU Temperature",
                self._format_value(
                    system.get("cpu_temperature_c"), "°C"
                )
            ),
            (
                "RAM Usage",
                self._format_value(
                    system.get("ram_usage_percent"), "%"
                )
            )
        ]

        image = Image.new(
            "1",
            (self.WIDTH, self.HEIGHT),
            255
        )

        draw = ImageDraw.Draw(image)

        # Header
        draw.text(
            (20, 15),
            "SYSTEM MONITOR",
            font=self._title_font,
            fill=0
        )

        draw.text(
            (780, 40),
            f"Updated: {datetime.now():%H:%M:%S}",
            font=self._label_font,
            fill=0,
            anchor="rb"
        )

        draw.line(
            (20, 55, 780, 55),
            fill=0,
            width=2
        )

        # Sensor cards
        for index, (label, value) in enumerate(values):

            column = index % 3
            row = index // 3

            x = 20 + column * 260
            y = 75 + row * 195

            draw.rectangle(
                (x, y, x + 240, y + 175),
                outline=0,
                width=2
            )

            draw.text(
                (x + 120, y + 35),
                label,
                font=self._label_font,
                fill=0,
                anchor="mm"
            )

            draw.text(
                (x + 120, y + 105),
                value,
                font=self._value_font,
                fill=0,
                anchor="mm"
            )

        return image

    @staticmethod
    def _format_value(value, unit):

        if value is None:
            return "N/A"

        return f"{value:.1f} {unit}"