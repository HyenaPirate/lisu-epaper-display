from events import events
from events.action import Action
from events.flag import Flag
from events.state import State


class MQTTContext:
    CONNECTING = Flag("mqtt_connecting", type(None), "Starting MQTT connection.")
    CONNECTED = Flag("mqtt_connected", type(None), "MQTT broker connected.")
    DISCONNECTED = Flag("mqtt_disconnected", type(None), "MQTT connection ended.")
    CONNECTION_FAILED = Flag("mqtt_connection_failed", str, "MQTT connection attempt failed.")

    HA_CONNECTED = Flag("ha_connected", type(None), "Home Assistant MQTT integration online.")
    HA_DISCONNECTED = Flag("ha_disconnected", type(None), "Home Assistant MQTT integration offline.")

    HA_IS_CONNECTED = State("ha_connected", bool, "Last known Home Assistant MQTT availability.")
    IS_CONNECTED = State("mqtt_connected", bool, "Connected to MQTT broker.")
    IS_RUNNING = State("mqtt_running", bool, "MQTT network loop requested to run.")

    def __init__(self, manager):
        events.register_context(type(self))
        for action in (
            Action("mqtt_connect", manager.connect, description="Start MQTT connection."),
            Action("mqtt_disconnect", manager.disconnect, description="Stop MQTT connection."),
            Action("mqtt_status", manager.get_status, description="Show MQTT connection status."),
        ):
            events.register_action(action)
