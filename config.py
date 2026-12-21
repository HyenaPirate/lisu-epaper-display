from pathlib import Path
import os

# MQTT
MQTT_ID = "pidisplay"
MQTT_TOPIC_PREFIX = "epaper-display"

DEVICE_ID = "epaper_display"
DEVICE_NAME = "E-Paper Display"

AVAILABILITY_TOPIC = f"{MQTT_TOPIC_PREFIX}/availability"

ACTION_COMMAND_TOPIC = f"{MQTT_TOPIC_PREFIX}/action/set"
ACTION_RESULT_TOPIC = f"{MQTT_TOPIC_PREFIX}/action/result"
ACTION_AVAILABLE_TOPIC = f"{MQTT_TOPIC_PREFIX}/action/available"

EVENT_TOPIC_PREFIX = f"{MQTT_TOPIC_PREFIX}/event"
STATE_TOPIC_PREFIX = f"{MQTT_TOPIC_PREFIX}/state"

DASHBOARD_CONFIG_TOPIC = f"{MQTT_TOPIC_PREFIX}/dashboard/config/set"
DASHBOARD_CONFIG_STATE_TOPIC = f"{MQTT_TOPIC_PREFIX}/dashboard/config/state"
DATA_TOPIC = f"{MQTT_TOPIC_PREFIX}/dashboard/data/set"

# Display
DISPLAY_WIDTH = 800
DISPLAY_HEIGHT = 480
SAFETY_MINIMUM = 5
MIN_REFRESH_INTERVAL = 180  # Seconds
MIN_PARTIAL_REFRESH_INTERVAL = 10
MAX_PARTIAL_REFRESHES = 20

# Media
LEDS = {"ledRed": 5, "ledBlue": 13, "led1": 12, "led2": 26, "led3": 20, "led4": 16, "led5": 6}
BUTTONS = {"button1": 7, "button2":27, "button3":22, "button4":23}
BUTTON_POLL_INTERVAL = 0.01
BUTTON_DEBOUNCE_INTERVAL = 0.05
AUDIO_DEVICE = "epaper"
BME_ADDRESS = 0x76


# Paths
PROJECT_ROOT = Path(os.environ.get("EPAPER_HOME", Path(__file__).resolve().parent))
_broker_file = PROJECT_ROOT / "storage" / "data" / "broker.txt"
RULES_PATH = PROJECT_ROOT / "storage" / "data" / "rules.json"
SETTINGS_PATH = PROJECT_ROOT / "storage" / "data" / "settings.json"
AUDIO_DIR = PROJECT_ROOT / "storage" / "assets" / "audio"
CPU_TEMP_PATH = Path("/sys/class/thermal/thermal_zone0/temp")

# User-configurable settings. Only these keys can be overridden.
DEFAULT_SETTINGS = {

    # SYSTEM
    "system_log_level": {
        "default": "INFO",
        "type": str,
        "choices": [
            "DEBUG",
            "INFO",
            "WARNING",
            "ERROR",
            "CRITICAL"
        ],
        "description": "Logging level at application startup."
    },

    # MQTT
    "mqtt_enabled": {
        "default": True,
        "type": bool,
        "description": "Enable MQTT communication at startup."
    },
    "mqtt_broker": {
        "default": _broker_file.read_text().strip() if _broker_file.is_file() else "localhost",
        "type": str,
        "description": "MQTT broker address."
    },
    "mqtt_port": {
        "default": 1883,
        "type": int,
        "minimum": 1,
        "maximum": 65535,
        "description": "MQTT broker port."
    },
    "mqtt_keepalive": {
        "default": 30,
        "type": int,
        "minimum": 5,
        "maximum": 65535,
        "description": "MQTT keepalive interval in seconds."
    },
    "mqtt_reconnect_interval": {
        "default": 5,
        "type": int,
        "minimum": 1,
        "maximum": 60,
        "description": "Initial MQTT reconnection delay in seconds."
    },


    # MODES
    "picture_image": {
        "default": "",
        "type": str,
        "description": "Picture filename relative to storage/assets/images.",
    },
    "dashboard_refresh_interval": {
        "default": 60.0,
        "type": float,
        "minimum": MIN_PARTIAL_REFRESH_INTERVAL,
        "description": "Dashboard update interval in seconds.",
    },
    "clock_time_font": {
        "default": "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "type": str,
        "description": "The font in which the time is displayed."
    },
    "clock_time_size": {
        "default": 220,
        "type": int,
        "minimum": 10,
        "description": "The size of the clock numbers."
    },
    "clock_date_font": {
        "default": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "type": str,
        "description": "The font in which the date is displayed."
    },
    "clock_date_size": {
        "default": 32,
        "type": int,
        "minimum": 5,
        "description": "The size of the date text."
    },
    "dashboard_text_font": {
        "default": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "type": str,
        "description": "Font used for dashboard information."
    },
    "dashboard_title_size": {
        "default": 30,
        "type": int,
        "minimum": 5,
        "description": "Dashboard title font size."
    },
    "dashboard_value_size": {
        "default": 26,
        "type": int,
        "minimum": 5,
        "description": "Dashboard measurement font size."
    },
    "dashboard_label_size": {
        "default": 18,
        "type": int,
        "minimum": 5,
        "description": "Dashboard label font size."
    },

    #SENSORS
    "sensor_background_measure": {
        "default": False,
        "type": bool,
        "description": "Enable periodic sensor measurements at startup. Allows for measurement based rules to activate no matter the mode or connection state.",
    },
    "sensor_measure_interval": {
        "default": 30.0,
        "type": float,
        "minimum": 1.0,
        "description": "Background sensor measurement interval in seconds.",
    },

    #LEDS
    "led_blink_default_interval_on": {
        "default": 1.0,
        "type": float,
        "minimum": 0.01,
        "description": "The default length an led will be on when using blink with no arguments."
    },
    "led_blink_default_interval_off": {
        "default": 1.0,
        "type": float,
        "minimum": 0.01,
        "description": "The default length an led will be off when using blink with no arguments."
    },
    "led_flash_default_length": {
        "default": 0.5,
        "type": float,
        "minimum": 0.01,
        "description": "The default length an led will be on when using flash with no arguments."
    },
    "led_blink_default_start_delay": {
        "default": 0.0,
        "type": float,
        "minimum": 0.0,
        "description": "Default delay before blinking begins."
    },
    "led_loading_animation_interval": {
        "default": 0.5,
        "type": float,
        "minimum": 0.01,
        "description": "Time between loading animation steps."
    },
    "led_connected_animation_interval_on": {
        "default": 0.3,
        "type": float,
        "minimum": 0.01,
        "description": "Connected animation illumination duration."
    },
    "led_connected_animation_interval_off": {
        "default": 0.1,
        "type": float,
        "minimum": 0.01,
        "description": "Connected animation pause duration."
    },
    "led_connected_animation_cycles": {
        "default": 3,
        "type": int,
        "minimum": 1,
        "description": "Number of flashes in the connected animation."
    },

    #AUDIO
    "audio_beep_default_frequency": {
        "default": 2000,
        "type": float,
        "minimum": 100,
        "description": "The frequency of an audio beep called with no arguments."
    },
    "audio_beep_default_duration": {
        "default": 0.2,
        "type": float,
        "minimum": 0.01,
        "description": "Default beep duration in seconds."
    },
    "audio_beep_default_volume": {
        "default": 0.5,
        "type": float,
        "minimum": 0.0,
        "maximum": 1.0,
        "description": "Default beep volume."
    },
    "audio_play_default_volume": {
        "default": 1.0,
        "type": float,
        "minimum": 0.0,
        "maximum": 1.0,
        "description": "Default audio file playback volume."
    }

}

from media.maintenance_settings import MAINTENANCE_SETTINGS
DEFAULT_SETTINGS.update(MAINTENANCE_SETTINGS)

from modes.page_settings import PAGE_SETTINGS
DEFAULT_SETTINGS.update(PAGE_SETTINGS)
from updater.options import OPTIONS
DEFAULT_SETTINGS.update(OPTIONS)