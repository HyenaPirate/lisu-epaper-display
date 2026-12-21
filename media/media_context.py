from dataclasses import dataclass

from .display_manager import DisplayManager
from .audio_manager import AudioManager
from .led_manager import LedManager
from .sensor_manager import SensorManager
from .button_manager import ButtonManager


@dataclass(frozen=True)
class MediaContext:

    display: DisplayManager
    audio: AudioManager
    leds: LedManager
    sensors: SensorManager
    buttons: ButtonManager
