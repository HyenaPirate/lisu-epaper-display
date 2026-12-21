from typing import TYPE_CHECKING

from events import events
from events.contexts.event_context import EventContext
from events.flag import Flag
from events.state import State
from events.action import Action

if TYPE_CHECKING:
    from media.sensor_manager import SensorManager


class SensorContext(EventContext):

    # ---------------------
    # FLAGS
    # ---------------------

    ENVIRONMENT_READ = Flag(
        "sensor_environment_read",
        dict,
        "Environmental data collected"
    )

    SYSTEM_READ = Flag(
        "sensor_system_read",
        dict,
        "System data collected"
    )

    ALL_READ = Flag(
        "sensor_all_read",
        dict,
        "Combined sensor data collected"
    )

    ENVIRONMENT_READ_FAILED = Flag(
        "sensor_environment_read_failed",
        str,
        "Environmental data collection failed"
    )

    SYSTEM_READ_FAILED = Flag(
        "sensor_system_read_failed",
        str,
        "System data collection failed"
    )

    # ---------------------
    # ENVIRONMENT STATES
    # ---------------------

    BME_AVAILABLE = State(
        "sensor_bme_available",
        bool,
        "BME280 sensor availability"
    )

    TEMPERATURE = State(
        "sensor_temperature_c",
        float,
        "Ambient temperature in Celsius"
    )

    HUMIDITY = State(
        "sensor_humidity_percent",
        float,
        "Relative humidity percentage"
    )

    PRESSURE = State(
        "sensor_pressure_hpa",
        float,
        "Atmospheric pressure in hPa"
    )

    # ---------------------
    # SYSTEM STATES
    # ---------------------

    CPU_TEMPERATURE = State(
        "sensor_cpu_temperature_c",
        float,
        "CPU temperature in Celsius"
    )

    CPU_USAGE = State(
        "sensor_cpu_usage_percent",
        float,
        "CPU usage percentage"
    )

    CPU_FREQUENCY = State(
        "sensor_cpu_frequency_mhz",
        float,
        "CPU frequency in MHz"
    )

    RAM_USAGE = State(
        "sensor_ram_usage_percent",
        float,
        "RAM usage percentage"
    )

    DISK_USAGE = State(
        "sensor_disk_usage_percent",
        float,
        "Disk usage percentage"
    )

    UPTIME = State(
        "sensor_uptime_seconds",
        int,
        "System uptime in seconds"
    )

    WORKER_RUNNING = State(
        "sensor_worker_running", bool, "Background measurement worker running"
    )

    MEASURE_INTERVAL = State(
        "sensor_measure_interval", float, "Background measurement interval in seconds"
    )

    # ---------------------
    # STATE MAPPINGS
    # ---------------------

    ENVIRONMENT_STATES = {
        "temperature_c": TEMPERATURE,
        "humidity_percent": HUMIDITY,
        "pressure_hpa": PRESSURE
    }

    SYSTEM_STATES = {
        "cpu_temperature_c": CPU_TEMPERATURE,
        "cpu_usage_percent": CPU_USAGE,
        "cpu_frequency_mhz": CPU_FREQUENCY,
        "ram_usage_percent": RAM_USAGE,
        "disk_usage_percent": DISK_USAGE,
        "uptime_seconds": UPTIME
    }

    # ---------------------
    # ACTIONS
    # ---------------------

    def __init__(self, sensor_manager: "SensorManager"):
        super().__init__()

        actions = [
            Action(
                name="sensor_read_environment",
                function=sensor_manager.read_environment,
                arguments=("force_new",),
                description="Read environmental sensor data"
            ),
            Action(
                name="sensor_read_system",
                function=sensor_manager.read_system,
                arguments=("force_new",),
                description="Read system metrics"
            ),
            Action(
                name="sensor_read_all",
                function=sensor_manager.read_all,
                arguments=("force_new",),
                description="Read all available sensor data"
            ),
            Action(
                name="sensor_start_worker",
                function=sensor_manager.start_worker,
                description="Start periodic background measurements"
            ),
            Action(
                name="sensor_stop_worker",
                function=sensor_manager.stop_worker,
                description="Stop periodic background measurements"
            ),
            Action(
                name="sensor_set_measure_interval",
                function=sensor_manager.set_measure_interval,
                arguments=("interval",),
                description="Set the background measurement interval in seconds"
            )
        ]

        for action in actions:
            events.register_action(action)
