import logging
import time
from copy import deepcopy
from queue import Empty, Full, Queue
from uuid import uuid4
from pathlib import Path
from threading import RLock

from PIL import Image

from config import DISPLAY_WIDTH, DISPLAY_HEIGHT, PROJECT_ROOT
from settings import settings
from .mode import Mode
from .dashboard_blocks.calendar_block import CalendarBlock
from .dashboard_blocks.graph_block import GraphBlock
from .dashboard_blocks.image_block import ImageBlock
from .dashboard_blocks.weather_block import WeatherBlock, warm_weather
from .dashboard_blocks import ClockBlock, TextBlock, DeviceBlock
from storage.file_manager import FileManager
from events import events
from events.contexts.mode_context import ModeContext
from events.contexts.mqtt_context import MQTTContext

logger = logging.getLogger(__name__)


class DashboardMode(Mode):
    BLOCK_TYPES = {
        "clock": ClockBlock,
        "text": TextBlock,
        "device": DeviceBlock,
        "image": ImageBlock,
        "calendar": CalendarBlock,
        "graph": GraphBlock,
        "weather": WeatherBlock,
    }
    CONFIG_PATH = PROJECT_ROOT / "storage" / "data" / "dashboard.json"

    INIT_TIMEOUT = 5.0
    RETRY_INTERVAL = 30.0

    def __init__(self, context, config_path=None, *, options=None):
        options = settings if options is None else options
        super().__init__(context=context,
                         update_interval=options.get("dashboard_refresh_interval"))
        self._lock = RLock()
        self._blocks = {}
        self._config = None
        self._config_path = Path(config_path) if config_path is not None else self.CONFIG_PATH
        self._inbox = Queue(maxsize=32)
        self._session_id = None
        self._awaiting_init = False
        self._init_deadline = float("inf")
        self._retry_at = 0.0
        self._link_changed = False
        self._link_event_pending = False
        self._last_online = None
        self._running = False

        # Preserve the hardware-free preview interface. Real modes wait for HA.
        if context is None:
            self.set_config(FileManager.load_json(self._config_path))

    def _online(self):
        return (events.get_state(MQTTContext.IS_CONNECTED) is True
                and events.get_state(MQTTContext.HA_IS_CONNECTED) is True)

    def _on_event(self, kind, name, value):
        if kind in ("state", "clear_state") and name in (
            MQTTContext.IS_CONNECTED.name, MQTTContext.HA_IS_CONNECTED.name
        ):
            # Only wake the mode thread; callbacks never touch blocks or files.
            with self._condition:
                if not self._running:
                    return
                if kind == "clear_state" or value is not True:
                    self._link_changed = True
                self._link_event_pending = True
                self._condition.notify_all()

    def _end_session(self):
        with self._condition:
            self._session_id = None
            self._awaiting_init = False
            self._init_deadline = float("inf")
            self._retry_at = 0.0
            while True:
                try:
                    self._inbox.get_nowait()
                except Empty:
                    break

    def _clear_remote_data(self):
        with self._lock:
            for block, _ in self._blocks.values():
                block.clear_data()

    def _request_initialization(self):
        with self._condition:
            # Keep the same session through timeouts and retries. Only a
            # lost connection or a stopped mode ends it.
            if self._session_id is None:
                self._session_id = uuid4().hex
            self._awaiting_init = True
            self._init_deadline = time.monotonic() + self.INIT_TIMEOUT
            self._retry_at = float("inf")
            session_id = self._session_id
        logger.info("Dashboard ready; requesting HA data (session %s)", session_id)
        if not events.flag(ModeContext.DASHBOARD_READY, session_id):
            self._init_deadline = float("inf")
            self._retry_at = time.monotonic() + self.RETRY_INTERVAL

    def receive_message(self, kind, payload):
        """Network-thread handoff; bounded and independent of the render lock."""
        if kind == "data" and type(payload.get("immediate", False)) is not bool:
            raise ValueError("immediate must be a boolean")
        with self._condition:
            if (not self._running or self._session_id is None
                    or payload.get("session_id") != self._session_id):
                return False
            try:
                self._inbox.put_nowait((kind, payload))
            except Full:
                return False
            self._condition.notify_all()
            return True

    def _service_messages(self):
        with self._condition:
            link_lost = self._link_changed
            self._link_changed = False
            self._link_event_pending = False
        online = self._online()
        if link_lost or not online:
            if self._session_id is not None:
                self._end_session()
                self._clear_remote_data()
                self.request_update()
            self._retry_at = 0.0
        if online and self._last_online is not True:
            self._retry_at = 0.0
        self._last_online = online
        if not online:
            return
        if self._session_id is None and time.monotonic() >= self._retry_at:
            self._request_initialization()

        # Bound each drain so continuous traffic cannot starve display rendering.
        for _ in range(32):
            try:
                kind, payload = self._inbox.get_nowait()
            except Empty:
                break
            if payload.get("session_id") != self._session_id:
                continue
            try:
                if kind == "config" or (kind == "init" and self._awaiting_init):
                    initializing = self._awaiting_init
                    self._apply_remote_config(payload)
                    self.request_update()
                    self._awaiting_init = False
                    self._init_deadline = float("inf")
                    self._retry_at = float("inf")
                    if initializing:
                        logger.info("Dashboard initialized from HA")
                    else:
                        logger.info("Dashboard layout updated from HA")
                elif not self._awaiting_init and kind == "data":
                    self.update_data(payload["data"])
                    if payload.get("immediate", False):
                        self.request_update()
            except (KeyError, ValueError, TypeError, OverflowError, RecursionError) as exc:
                logger.warning("Dashboard %s rejected: %s", kind, exc)

        # Process queued responses before checking the timeout. A timeout only
        # ends the wait, not the session: delayed responses remain valid.
        now = time.monotonic()
        if self._awaiting_init and now >= self._init_deadline:
            logger.warning("Dashboard initialization timed out; using saved/current layout; session remains open")
            self._init_deadline = float("inf")
            self._retry_at = now + self.RETRY_INTERVAL
        if self._awaiting_init and now >= self._retry_at:
            self._request_initialization()

    def _service_work(self):
        if self._running:
            self._service_messages()

    def _has_service_work(self):
        return self._running and (
            self._link_event_pending or not self._inbox.empty()
        )

    def _next_service_deadline(self):
        if self._running and self._awaiting_init:
            return min(self._init_deadline, self._retry_at)
        return float("inf")

    def _apply_remote_config(self, payload):
        if not isinstance(payload.get("data"), dict):
            raise ValueError("Dashboard initialization/config requires a data object")
        self.set_config(payload["config"], data=payload["data"], persist=True)

    def _load_fallback(self):
        try:
            self.set_config(FileManager.load_json(self._config_path))
            logger.info("Dashboard loaded saved configuration")
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            logger.warning("No usable saved dashboard: %s", exc)
            self.set_config({
                "version": 1, "rows": 2, "columns": 1,
                "blocks": [
                    {"id": "clock", "type": "clock", "row": 0, "column": 0},
                    {"id": "note", "type": "text", "row": 1, "column": 0,
                     "config": {"text": "Dashboard configuration unavailable"}},
                ],
            })

    def run(self, stop_event):
        with self._condition:
            self._running = True
        subscribed = False
        try:
            events.subscribe(self._on_event)
            subscribed = True
            # No network handshake or block construction until the initial full
            # refresh is allowed. Stop requests interrupt this wait immediately.
            while not stop_event.is_set():
                cooldown = self.context.display.get_refresh_cooldown(partial=False, force=self._force_requested)
                if cooldown <= 0:
                    break
                self._set_waiting(True)
                stop_event.wait(min(cooldown, 0.25))
            if stop_event.is_set():
                return
            startup_deadline = time.monotonic() + self.INIT_TIMEOUT
            self._service_messages()
            while self._awaiting_init and not stop_event.is_set():
                remaining = startup_deadline - time.monotonic()
                if remaining <= 0:
                    # Fall back for the first frame, but keep accepting HA
                    # responses and retrying through the normal render loop.
                    self._service_messages()
                    break
                with self._condition:
                    self._condition.wait(timeout=min(remaining, 0.1))
                if not stop_event.is_set():
                    self._service_messages()
            if stop_event.is_set():
                return
            if self._config is None:
                self._load_fallback()
            warm_weather(list(self._blocks.values()), stop_event)
            super().run(stop_event)
        finally:
            with self._condition:
                self._running = False
            self._end_session()
            if subscribed:
                events.unsubscribe(self._on_event)
            self._set_waiting(False)

    @staticmethod
    def _integer(value, name, minimum):
        if type(value) is not int or value < minimum:
            raise ValueError(f"{name} must be an integer >= {minimum}")
        return value

    @staticmethod
    def _axis(total, count, padding, gap, start, span):
        # Integer boundaries distribute leftover pixels across the grid.
        usable = total - 2 * padding - (count - 1) * gap
        left = padding + (start * usable) // count + start * gap
        right = (padding + ((start + span) * usable) // count
                 + (start + span - 1) * gap)
        return left, right

    def set_config(self, config, *, data=None, persist=False):
        """Validate layout and initial data before replacing the current blocks."""
        if not isinstance(config, dict):
            raise ValueError("Dashboard config must be an object")
        config = deepcopy(config)
        if type(config.get("version", 1)) is not int or config.get("version", 1) != 1:
            raise ValueError("Unsupported dashboard version")
        rows = self._integer(config.get("rows"), "rows", 1)
        columns = self._integer(config.get("columns"), "columns", 1)
        padding = self._integer(config.get("padding", 10), "padding", 0)
        gap = self._integer(config.get("gap", 8), "gap", 0)
        if (DISPLAY_WIDTH - 2 * padding - (columns - 1) * gap < columns
                or DISPLAY_HEIGHT - 2 * padding - (rows - 1) * gap < rows):
            raise ValueError("Grid does not fit the display")
        definitions = config.get("blocks")
        if not isinstance(definitions, list):
            raise ValueError("blocks must be an array")
        blocks = {}
        rectangles = []
        for definition in definitions:
            if not isinstance(definition, dict):
                raise ValueError("Block definition must be an object")
            block_id = definition.get("id")
            if not isinstance(block_id, str) or not block_id.strip() or block_id in blocks:
                raise ValueError(f"Invalid or duplicate block ID: {block_id!r}")
            kind = definition.get("type")
            if not isinstance(kind, str) or kind not in self.BLOCK_TYPES:
                raise ValueError(f"Unsupported block type: {kind!r}")
            row = self._integer(definition.get("row"), "row", 0)
            col = self._integer(definition.get("column"), "column", 0)
            rs = self._integer(definition.get("row_span", 1), "row_span", 1)
            cs = self._integer(definition.get("column_span", 1), "column_span", 1)
            if row + rs > rows or col + cs > columns:
                raise ValueError(f"Block outside grid: {block_id}")
            if any(row < r2 and row + rs > r1 and col < c2 and col + cs > c1
                   for r1, c1, r2, c2 in rectangles):
                raise ValueError(f"Overlapping block: {block_id}")
            rectangles.append((row, col, row + rs, col + cs))
            x1, x2 = self._axis(DISPLAY_WIDTH, columns, padding, gap, col, cs)
            y1, y2 = self._axis(DISPLAY_HEIGHT, rows, padding, gap, row, rs)
            block = self.BLOCK_TYPES[kind](definition.get("config", {}))
            blocks[block_id] = (block, (x1, y1, x2, y2))
        if data is not None:
            self._apply_data(blocks, data)
        with self._lock:
            self._config = config
            self._blocks = blocks
        if persist:
            try:
                FileManager.save_json(self._config_path, config)
            except (OSError, ValueError, TypeError, RecursionError):
                # A valid live layout is still usable even if disk storage fails.
                logger.exception("Could not save dashboard configuration")

    def update_data(self, data):
        """Apply a mapping of block IDs to normalized data dictionaries."""
        with self._lock:
            self._apply_data(self._blocks, data)

    @staticmethod
    def _apply_data(blocks, data):
        if not isinstance(data, dict):
            raise ValueError("Dashboard data must be an object")
        for block_id, value in data.items():
            if block_id not in blocks or not isinstance(value, dict):
                raise ValueError(f"Invalid data for block: {block_id}")
        for block_id, value in data.items():
            blocks[block_id][0].update_data(value)

    def render(self):
        if not self._running:
            with self._lock:
                blocks = list(self._blocks.values())
            warm_weather(blocks)
        image = Image.new("1", (DISPLAY_WIDTH, DISPLAY_HEIGHT), 1)
        with self._lock:
            for block, (x1, y1, x2, y2) in self._blocks.values():
                if isinstance(block, WeatherBlock):
                    block.prepare(self.request_update if self._running else None)
                elif isinstance(block, ImageBlock):
                    block.prepare(x2 - x1, y2 - y1)
                image.paste(block.render(x2 - x1, y2 - y1), (x1, y1))
        return image
