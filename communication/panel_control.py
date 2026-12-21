"""Application-side management. Never run rendering or persistence on the Paho thread."""
import base64
import io
import logging
from concurrent.futures import ThreadPoolExecutor
from enum import Enum
from inspect import Parameter
from pathlib import Path
from threading import BoundedSemaphore
from types import SimpleNamespace
from typing import get_args

from PIL import ImageFont
from config import MQTT_TOPIC_PREFIX
from events import events
from events.condition import Operator
from settings import settings
from .console_session import Consoles
from .panel_wire import pack, unpack

REQUEST = MQTT_TOPIC_PREFIX + "/panel/request"
REPLY = MQTT_TOPIC_PREFIX + "/panel/reply"
LOG = logging.getLogger(__name__)


def describe(t):
    types = get_args(t) or (t,)
    t = next((part for part in types if part is not type(None)), type(None))
    if isinstance(t, type) and issubclass(t, Enum):
        return {"type": "enum", "choices": [v.value for v in t]}
    return {"type": getattr(t, "__name__", "str")}


def action_info(a):
    from events.contexts.led_context import LedID
    params = []
    for p in a.parameters:
        item = {"name": p.name, "required": p.default is Parameter.empty, **describe(p.annotation)}
        if (a.name, p.name) in (("audio_play_sound", "filename"), ("mode_temporary", "audio")):
            item["file_kind"] = "audio"
        if p.name == "led_id":
            item["choices"] = [led.value for led in LedID]
        if p.name == "mode_name":
            item["choices"] = ["Clock", "Dashboard", "OfflineDashboard", "Picture"]
        if not item["required"]:
            item["default"] = p.default
        params.append(item)
    return {"name": a.name, "description": a.description, "parameters": params}


def menu():
    def defs(items):
        return [{"name": i.name, "description": i.description, **describe(i.value_type)}
                for i in sorted(items, key=lambda x: x.name)]
    return {"settings": settings.get_all(),
            "definitions": {k: {**v, "type": v["type"].__name__}
                            for k, v in settings.get_definitions().items()},
            "rules": [r.to_dict() for r in events.get_rules()],
            "flags": defs(events.get_flags()), "states": defs(events.get_state_definitions()),
            "operators": [op.value for op in Operator],
            "actions": [action_info(a) for a in sorted(events.get_actions(), key=lambda a: a.name)]}


def validate_fonts(options, changes):
    for k in changes:
        if k.endswith("_size") and options[k] > 1600:
            raise ValueError("Maximum panel font size is 1600")
        if k.endswith("_font"):
            path = Path(options[k]).resolve(strict=True)
            if path.suffix.lower() not in (".ttf", ".otf", ".ttc"):
                raise ValueError("Choose a TrueType or OpenType font on the Pi")
            ImageFont.truetype(str(path), 16)


def preview(mode, options, layout=None, data=None):
    from modes.clock_mode import ClockMode
    from modes.dashboard_mode import DashboardMode
    from modes.offline_dashboard_mode import OfflineDashboardMode
    from events.contexts.sensor_context import SensorContext
    if mode == "Clock":
        frame = ClockMode(None, options=options)
    elif mode == "OfflineDashboard":
        states = events.get_state_snapshot()
        def cached(mapping):
            return {k: states.get(s.name) for k, s in mapping.items()}
        values = {"environment": cached(SensorContext.ENVIRONMENT_STATES),
                  "system": cached(SensorContext.SYSTEM_STATES)}
        context = SimpleNamespace(sensors=SimpleNamespace(read_all=lambda: values))
        frame = OfflineDashboardMode(context, options=options)
    elif mode == "Picture":
        from modes.picture_mode import PictureMode
        frame = PictureMode(None, options=options)
    elif mode == "Dashboard":
        frame = DashboardMode(SimpleNamespace())
        frame.set_config(layout, data=data, persist=False)
    else:
        raise ValueError("Unknown mode")
    output = io.BytesIO()
    frame.render().save(output, "PNG")
    return base64.b64encode(output.getvalue()).decode("ascii")


class PanelControl:
    def __init__(self, modes):
        self.consoles = Consoles()
        self.modes = modes
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Panel")
        self.slots = BoundedSemaphore(6)
        from collections import deque
        self.seen = deque(maxlen=512)

    def submit(self, client, message):
        if message.retain or len(message.payload) > 512000 or not self.slots.acquire(False):
            return
        try:
            self.pool.submit(self._work, client, message.payload)
        except RuntimeError:
            self.slots.release()

    def _work(self, client, raw):
        try:
            try:
                request = unpack(raw)
                rid = request["id"]
                if not isinstance(rid, str) or len(rid) != 32 or rid in self.seen:
                    return
            except (TypeError, KeyError, ValueError, RecursionError):
                return
            self.seen.append(rid)
            try:
                value = self.handle(request["operation"], request.get("args", {}))
                packet = pack({"id": rid, "value": value})
            except Exception as exc:
                LOG.warning("Panel operation failed: %s", exc)
                packet = pack({"id": rid, "error": str(exc)[:500]})
            client.publish(REPLY, packet, qos=0, retain=False)
        finally:
            self.slots.release()

    def handle(self, op, args):
        if op in ("media_list", "media_stat", "media_remove", "media_pull"):
            from storage.media_sync import handle
            return handle(op, args)
        if op == "console":
            return self.consoles.handle(args)
        if op == "images":
            from modes.dashboard_blocks.image_block import list_images
            return list_images()
        if op == "frame":
            frame = self.modes.context.display.get_current_frame()
            if frame is None:
                raise ValueError("No frame available since Pi startup")
            output = io.BytesIO()
            frame.save(output, "PNG")
            return base64.b64encode(output.getvalue()).decode("ascii")
        if op == "read":
            return menu()
        if op == "rule":
            events.edit_from_panel(args.get("original"), args.get("replacement"))
            return [r.to_dict() for r in events.get_rules()]
        if op not in ("preview", "save", "apply"):
            raise ValueError("Unknown operation")
        changes = args.get("changes", {})
        mode = args.get("mode")
        if op != "save":
            if mode not in self.modes.modes:
                raise ValueError("Unknown mode")
            for k in changes:
                allowed = (k == "picture_image" if mode == "Picture" else
                           k.startswith("clock_") if mode == "Clock" else
                           k == "dashboard_refresh_interval" if mode == "Dashboard" else
                           k.startswith("dashboard_"))
                if not allowed:
                    raise ValueError("Unexpected mode setting")
        def check(options):
            validate_fonts(options, changes)
        if not isinstance(args.get("expected"), dict):
            raise ValueError("Missing settings snapshot")
        opts = settings.prepare(changes, args["expected"], save=op != "preview", check=check)
        if op == "preview":
            return preview(mode, opts, args.get("layout"), args.get("data"))
        if op == "apply" and not self.modes.apply_mode(mode):
            raise RuntimeError("Settings saved but mode request rejected")
        return opts

    def close(self):
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.consoles.close()
