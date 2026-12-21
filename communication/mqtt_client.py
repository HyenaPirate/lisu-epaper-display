import json
import logging
from concurrent.futures import CancelledError
from enum import Enum
from inspect import Parameter, signature
from threading import BoundedSemaphore, Lock, RLock

import paho.mqtt.client as mqtt

from config import (
    ACTION_AVAILABLE_TOPIC,
    ACTION_COMMAND_TOPIC,
    ACTION_RESULT_TOPIC,
    AVAILABILITY_TOPIC,
    EVENT_TOPIC_PREFIX,
    MQTT_ID,
    MQTT_TOPIC_PREFIX,
    STATE_TOPIC_PREFIX,
)
from communication.panel_control import PanelControl, REQUEST
from events import events
from events.contexts.mqtt_context import MQTTContext
from events.contexts.mode_context import ModeContext
from settings import settings

logger = logging.getLogger(__name__)
_MAX_COMMAND_BYTES = 16_384
_MAX_PENDING_ACTIONS = 32
HA_STATUS_TOPIC = "homeassistant/status"
DASHBOARD_READY_TOPIC = f"{MQTT_TOPIC_PREFIX}/dashboard/ready"
DASHBOARD_INCOMING = {
    f"{MQTT_TOPIC_PREFIX}/dashboard/init": "init",
    f"{MQTT_TOPIC_PREFIX}/dashboard/config/set": "config",
    f"{MQTT_TOPIC_PREFIX}/dashboard/data/set": "data",
}
_MAX_DASHBOARD_BYTES = 131_072


def _json_default(value):
    if isinstance(value, Enum):
        return value.value
    raise TypeError(f"Not JSON serializable: {type(value).__name__}")


def _encode(value):
    return json.dumps(value, default=_json_default, allow_nan=False)


def _reject_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


class MQTTClient:
    def __init__(self, mode_manager=None):
        self._mode_manager = mode_manager
        self._panel = PanelControl(mode_manager)
        self._lock = Lock()
        self._lifecycle_lock = RLock()
        self._client = None
        self._connected = False
        self._ha_connected = None
        self._stopping = False
        self._closed = False
        self._broker = None
        self._port = None
        self._pending_actions = BoundedSemaphore(_MAX_PENDING_ACTIONS)

        MQTTContext(self)
        events.update_state(MQTTContext.IS_CONNECTED, False)
        events.update_state(MQTTContext.IS_RUNNING, False)
        events.clear_state(MQTTContext.HA_IS_CONNECTED)
        events.subscribe(self._on_event)

    def connect(self):
        """Start Paho's background connection loop without waiting for CONNACK."""
        with self._lifecycle_lock:
            with self._lock:
                if self._closed or self._stopping:
                    return False
                if self._client is not None:
                    return True

                broker = settings.get("mqtt_broker")
                port = settings.get("mqtt_port")
                keepalive = settings.get("mqtt_keepalive")
                delay = settings.get("mqtt_reconnect_interval")

                client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=MQTT_ID)
                client.will_set(AVAILABILITY_TOPIC, "offline", qos=1, retain=True)
                client.reconnect_delay_set(min_delay=delay, max_delay=60)
                client.on_connect = self._on_connect
                client.on_connect_fail = self._on_connect_fail
                client.on_disconnect = self._on_disconnect
                client.on_message = self._on_message

                self._client = client
                self._broker, self._port = broker, port
                events.flag(MQTTContext.CONNECTING)
                try:
                    client.connect_async(broker, port, keepalive=keepalive)
                    rc = client.loop_start()
                    if rc != mqtt.MQTT_ERR_SUCCESS:
                        raise RuntimeError(f"loop_start failed: {rc}")
                except Exception as exc:
                    self._client = None
                    events.update_state(MQTTContext.IS_RUNNING, False)
                    events.flag(MQTTContext.CONNECTION_FAILED, str(exc))
                    logger.exception("Could not start MQTT client")
                    return False

                events.update_state(MQTTContext.IS_RUNNING, True)
                logger.info("MQTT connection started: %s:%s", broker, port)
                return True

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        with self._lock:
            if client is not self._client or self._stopping or self._closed:
                return
            if reason_code.is_failure:
                events.flag(MQTTContext.CONNECTION_FAILED, str(reason_code))
                logger.warning("MQTT connection rejected: %s", reason_code)
                return
            self._connected = True
            events.update_state(MQTTContext.IS_CONNECTED, True)
            events.flag(MQTTContext.CONNECTED)
            # Hold the same lock used by live event publishing, so a snapshot
            # cannot overwrite a newer notification from the event worker.
            client.subscribe(REQUEST, qos=0)
            rc, _ = client.subscribe(ACTION_COMMAND_TOPIC, qos=0)
            if rc != mqtt.MQTT_ERR_SUCCESS:
                logger.error("Could not subscribe to action topic: %s", rc)
            rc, _ = client.subscribe(HA_STATUS_TOPIC, qos=1)
            if rc != mqtt.MQTT_ERR_SUCCESS:
                logger.error("Could not subscribe to HA status topic: %s", rc)
            if self._mode_manager is not None:
                for topic in DASHBOARD_INCOMING:
                    rc, _ = client.subscribe(topic, qos=1)
                    if rc != mqtt.MQTT_ERR_SUCCESS:
                        logger.error("Could not subscribe to %s: %s", topic, rc)
            self._publish_actions_locked(client)
            self._publish_snapshot_locked(client)
            client.publish(AVAILABILITY_TOPIC, "online", qos=1, retain=True)
            logger.info("MQTT connected")

    def _on_connect_fail(self, client, userdata):
        with self._lock:
            if client is not self._client or self._stopping or self._closed:
                return
            events.flag(MQTTContext.CONNECTION_FAILED, "TCP connection failed")
            logger.warning("MQTT connection failed; Paho will retry")

    def _set_ha_status_locked(self, connected: bool | None):
        """Update HA availability; caller holds _lock."""
        if self._ha_connected is connected:
            return
        self._ha_connected = connected
        if connected is None:
            events.clear_state(MQTTContext.HA_IS_CONNECTED)
            logger.info("Home Assistant availability unknown")
            return
        events.update_state(MQTTContext.HA_IS_CONNECTED, connected)
        events.flag(MQTTContext.HA_CONNECTED if connected else MQTTContext.HA_DISCONNECTED)
        logger.info("Home Assistant MQTT status: %s", "online" if connected else "offline")

    def _mark_disconnected(self):
        # Caller holds _lock.
        if self._connected:
            self._connected = False
            events.update_state(MQTTContext.IS_CONNECTED, False)
            self._set_ha_status_locked(None)
            events.flag(MQTTContext.DISCONNECTED)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        with self._lock:
            if client is not self._client:
                return
            self._mark_disconnected()
            logger.info("MQTT disconnected: %s", reason_code)

    def _publish_locked(self, client, topic, value, *, retain=False, qos=0):
        """Caller holds _lock. Queue a publication; never wait for its ACK."""
        try:
            payload = _encode(value)
            info = client.publish(topic, payload, qos=qos, retain=retain)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                logger.debug("MQTT publish not accepted: %s (%s)", topic, info.rc)
                return False
            return True
        except (TypeError, ValueError, OverflowError, RuntimeError, OSError):
            logger.warning("Could not publish MQTT topic %s", topic, exc_info=True)
            return False

    @staticmethod
    def _valid_topic_name(name):
        return isinstance(name, str) and bool(name) and not any(
            char in name for char in ("/", "+", "#", "\x00")
        )

    def _clear_state_locked(self, client, name):
        try:
            info = client.publish(f"{STATE_TOPIC_PREFIX}/{name}", b"", qos=1, retain=True)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                logger.debug("MQTT state removal not accepted: %s", name)
        except (ValueError, RuntimeError, OSError):
            logger.warning("Could not clear MQTT state %s", name, exc_info=True)

    def _publish_snapshot_locked(self, client):
        snapshot = events.get_state_snapshot()
        for definition in events.get_state_definitions():
            name = definition.name
            if not self._valid_topic_name(name):
                continue
            if name in snapshot:
                self._publish_locked(client, f"{STATE_TOPIC_PREFIX}/{name}",
                                     snapshot[name], retain=True, qos=1)
            else:
                # Remove obsolete retained values for known but unavailable states.
                self._clear_state_locked(client, name)

    def _publish_actions_locked(self, client):
        available = []
        for action in sorted(events.get_remote_actions(), key=lambda a: a.name):
            parameters = []
            try:
                # Do not evaluate forward references in annotations.
                params = signature(action.function).parameters
                for name in action.arguments:
                    parameter = params[name]
                    annotation = parameter.annotation
                    item = {"name": name, "required": parameter.default is Parameter.empty}
                    if annotation is not Parameter.empty:
                        item["type"] = getattr(annotation, "__name__", str(annotation))
                    if parameter.default is not Parameter.empty:
                        try:
                            item["default"] = json.loads(_encode(parameter.default))
                        except (TypeError, ValueError, OverflowError):
                            pass
                    parameters.append(item)
            except (TypeError, ValueError, KeyError):
                logger.warning("Could not describe action %s", action.name, exc_info=True)
                continue
            available.append({"name": action.name, "description": action.description,
                              "parameters": parameters})
        self._publish_locked(client, ACTION_AVAILABLE_TOPIC, available, retain=True, qos=1)

    def _on_event(self, kind, name, value):
        """EventManager subscriber. Do not wait for network acknowledgements."""
        if not self._valid_topic_name(name):
            return
        with self._lock:
            client = self._client
            if client is None or not self._connected or self._stopping or self._closed:
                return
            if kind == "flag":
                if name == ModeContext.DASHBOARD_READY.name:
                    self._publish_locked(client, DASHBOARD_READY_TOPIC,
                                         {"session_id": value}, qos=1)
                self._publish_locked(client, f"{EVENT_TOPIC_PREFIX}/{name}", value)
            elif kind == "state":
                self._publish_locked(client, f"{STATE_TOPIC_PREFIX}/{name}", value,
                                     retain=True, qos=1)
            elif kind == "clear_state":
                self._clear_state_locked(client, name)

    def _send_result(self, client, response):
        with self._lock:
            if client is not self._client or not self._connected or self._stopping or self._closed:
                return
            self._publish_locked(client, ACTION_RESULT_TOPIC, response)

    def _on_action_done(self, client, response, future):
        # EventManager may cancel a Future while holding its internal lock.
        # Avoid taking the MQTT lock in that case (lock-order inversion).
        try:
            result = future.result()
        except CancelledError:
            return
        except Exception as exc:
            logger.warning("Remote action %s failed: %s", response["name"], exc)
            response.update(success=False, error=str(exc))
        else:
            response.update(success=True)
            try:
                response["result"] = json.loads(_encode(result))
            except (TypeError, ValueError, OverflowError, RecursionError):
                response["result_unavailable"] = True
        finally:
            self._pending_actions.release()
        self._send_result(client, response)

    def _on_ha_status(self, client, payload):
        with self._lock:
            if client is not self._client or not self._connected or self._stopping or self._closed:
                return
            if payload == b"online":
                self._set_ha_status_locked(True)
            elif payload == b"offline":
                self._set_ha_status_locked(False)
            elif payload == b"":
                # A live empty publication can clear a retained status.
                self._set_ha_status_locked(None)
            else:
                logger.warning("Ignoring unexpected Home Assistant status payload")

    def _on_dashboard_message(self, client, message):
        with self._lock:
            if client is not self._client or not self._connected or self._stopping or self._closed:
                return
        if self._mode_manager is None:
            return
        try:
            if message.retain:
                raise ValueError("Retained dashboard messages are not accepted")
            if len(message.payload) > _MAX_DASHBOARD_BYTES:
                raise ValueError("Dashboard message is too large")
            payload = json.loads(message.payload.decode("utf-8"), parse_constant=_reject_constant)
            if not isinstance(payload, dict):
                raise ValueError("Expected a JSON object")
            kind = DASHBOARD_INCOMING[message.topic]
            # The mode's queue is bounded; no rendering, disk writes or waits here.
            if not self._mode_manager.handle_dashboard_message(kind, payload):
                logger.debug("Dashboard message ignored (inactive, stale session or queue full)")
        except (ValueError, TypeError, RecursionError, OverflowError) as exc:
            logger.warning("Dashboard message rejected: %s", exc)

    def _on_message(self, client, userdata, message):
        if message.topic == REQUEST:
            with self._lock:
                if client is self._client and self._connected and not self._closed and not self._stopping:
                    self._panel.submit(client, message)
            return
        if message.topic in DASHBOARD_INCOMING:
            self._on_dashboard_message(client, message)
            return
        if message.topic == HA_STATUS_TOPIC:
            self._on_ha_status(client, message.payload)
            return
        if message.topic != ACTION_COMMAND_TOPIC:
            return
        with self._lock:
            if client is not self._client or not self._connected or self._stopping or self._closed:
                return
        response = {"name": None}
        reserved = False
        try:
            if message.retain:
                raise ValueError("Retained action commands are not accepted")
            if len(message.payload) > _MAX_COMMAND_BYTES:
                raise ValueError("Action command is too large")
            payload = json.loads(message.payload.decode("utf-8"), parse_constant=_reject_constant)
            if not isinstance(payload, dict):
                raise ValueError("Expected a JSON object")
            request_id = payload.get("request_id")
            if request_id is not None:
                if not isinstance(request_id, str) or not request_id or len(request_id) > 128:
                    raise ValueError("request_id must be a nonempty string of at most 128 characters")
                response["request_id"] = request_id
            name = payload.get("name")
            if not isinstance(name, str) or not name:
                raise ValueError("Expected a nonempty action name")
            response["name"] = name
            arguments = payload.get("arguments", {})
            if not isinstance(arguments, dict):
                raise ValueError("arguments must be a JSON object")
            if not events.get_action(name).remote_access:
                raise ValueError(f"Action '{name}' is not remotely accessible")
            if not self._pending_actions.acquire(blocking=False):
                raise RuntimeError("Too many pending remote actions")
            reserved = True
            future = events.submit_action(name, **arguments)
        except Exception as exc:
            if reserved:
                self._pending_actions.release()
            response.update(success=False, error=str(exc))
            logger.warning("MQTT action rejected: %s", exc)
            self._send_result(client, response)
            return
        # No waiting here: the event system owns the action execution.
        future.add_done_callback(lambda done: self._on_action_done(client, response, done))

    def disconnect(self):
        """Stop the network loop, including pending automatic reconnects."""
        with self._lifecycle_lock:
            with self._lock:
                if self._stopping:
                    return False
                client = self._client
                if client is None:
                    return True
                self._stopping = True
                connected = self._connected

            # Never hold _lock while waiting for Paho callbacks or the network loop.
            try:
                if connected:
                    try:
                        info = client.publish(AVAILABILITY_TOPIC, "offline", qos=1, retain=True)
                        info.wait_for_publish(timeout=2)
                        if not info.is_published():
                            logger.warning("MQTT offline publication not acknowledged")
                    except (RuntimeError, ValueError, OSError):
                        logger.warning("Could not publish MQTT offline status", exc_info=True)
                client.disconnect()
            finally:
                try:
                    client.loop_stop()
                finally:
                    with self._lock:
                        self._mark_disconnected()
                        self._client = None
                        self._stopping = False
                        events.update_state(MQTTContext.IS_RUNNING, False)
            return True

    def get_status(self):
        with self._lock:
            return {
                "running": self._client is not None and not self._stopping,
                "connected": self._connected,
                "ha_connected": self._ha_connected,
                "broker": self._broker,
                "port": self._port,
            }

    def close(self):
        with self._lifecycle_lock:
            with self._lock:
                self._closed = True
            try:
                self.disconnect()
            finally:
                events.unsubscribe(self._on_event)
                self._panel.close()
