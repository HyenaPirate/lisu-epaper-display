import logging
from contextlib import ExitStack
from communication.logging_control import set_log_level

from communication.keyboard_manager import KeyboardManager
from media.led_manager import LedManager
from media.audio_manager import AudioManager
from media.sensor_manager import SensorManager
from media.display_manager import DisplayManager
from media.media_context import MediaContext
from modes.mode_manager import ModeManager
from media.button_manager import ButtonManager
from storage.rule_store import RuleStore
from config import RULES_PATH
from events import events
from settings import settings
from updater.manager import UpdateManager

from communication.mqtt_client import MQTTClient
from events.clock_trigger import ClockTrigger
from media.maintenance_manager import MaintenanceManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(threadName)s] [%(name)s] %(levelname)s: %(message)s"
)
logger = logging.getLogger(__name__)


def _initialize_context(stack: ExitStack) -> MediaContext:
    display = DisplayManager()
    stack.callback(display.close)

    audio = AudioManager()
    stack.callback(audio.close)

    leds = LedManager()
    stack.callback(leds.close)

    sensors = SensorManager()
    stack.callback(sensors.close)

    buttons = ButtonManager()
    stack.callback(buttons.close)

    return MediaContext(display=display, audio=audio, leds=leds, sensors=sensors, buttons=buttons)


def main():
    maintenance = None
    # The control stack unwinds first. Hardware workers remain available
    # until the event system has finished its currently executing job.
    with ExitStack() as hardware, ExitStack() as control:
        control.callback(events.stop)

        try:
            settings.load()
            set_log_level(settings.get("system_log_level"))
            context = _initialize_context(hardware)

            modes = ModeManager(context=context)
            control.callback(modes.close)

            updates = UpdateManager()
            control.callback(updates.stop.set)
            keyboard = KeyboardManager()
            control.callback(keyboard.close)

            # Last registered, first called: reject new work before stopping producers.
            mqtt_client = MQTTClient(mode_manager=modes)

            control.callback(context.buttons.close)
            control.callback(mqtt_client.close)
            control.callback(events.begin_shutdown)

            maintenance = MaintenanceManager(context.display, modes)
            clock_trigger = ClockTrigger()
            RULES_PATH.parent.mkdir(parents=True, exist_ok=True)
            try:
                with RULES_PATH.open("x", encoding="utf-8") as initial:
                    initial.write("[]\n")
            except FileExistsError:
                pass
            rule_store = RuleStore(RULES_PATH)
            if not events.load_rules(rule_store):
                logger.warning("Rules could not be loaded; continuing without loaded rules.")

            events.start()
            updates.start()

            if settings.get("mqtt_enabled"):
                mqtt_client.connect()

            context.buttons.start()
            if settings.get("sensor_background_measure"):
                context.sensors.start_worker()
            modes.run()
            clock_trigger.start()
            control.callback(clock_trigger.close)
            maintenance.run_console(keyboard)

        except KeyboardInterrupt:
            print("\nShutting down...")

    print("Shutdown complete.")
    if maintenance is not None:
        maintenance.finish_reboot()


if __name__ == "__main__":
    main()
