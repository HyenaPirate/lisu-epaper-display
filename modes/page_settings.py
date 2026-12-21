"""Calendar and Weather entries for config.DEFAULT_SETTINGS."""

WEEKDAYS = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
FOOTER = "LOCAL TIME    /    °C    /    % PRECIPITATION"

PAGE_SETTINGS = {
    "calendar_first_day": {
        "type": str,
        "default": "Sunday",
        "choices": list(WEEKDAYS),
        "description": "First column of the monthly calendar.",
    },
    "calendar_adjacent_opacity": {
        "type": int,
        "default": 0,
        "minimum": 0,
        "maximum": 100,
        "description": "Previous and next month dates, from 0 (hidden) to 100 (solid black).",
    },
    "weather_cities": {
        "type": str,
        "default": "",
        "description": "One to four cities separated by semicolons, e.g. Kraków, PL; Berlin, DE. Empty uses weather.json.",
    },
    "weather_forecast_count": {
        "type": int,
        "default": 6,
        "minimum": 1,
        "maximum": 8,
        "description": "Future columns, one every four hours. Six covers the next day.",
    },
    "weather_update_interval": {
        "type": int,
        "default": 1800,
        "minimum": 300,
        "maximum": 21600,
        "description": "Seconds between regular weather downloads (300 to 21600).",
    },
    "weather_show_footer": {
        "type": bool,
        "default": True,
        "description": "Show the weather footnote. When hidden, the provider credit moves into the header.",
    },
    "weather_footer_text": {
        "type": str,
        "default": FOOTER,
        "description": "Custom weather footnote. This label does not change units.",
    },
}
