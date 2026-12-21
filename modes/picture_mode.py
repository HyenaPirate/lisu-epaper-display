import json
import logging
import math
import random
import time
from dataclasses import dataclass

from PIL import Image

from config import PROJECT_ROOT, MIN_PARTIAL_REFRESH_INTERVAL
from settings import settings
from .mode import Mode
from .image_renderer import render_image, SIZING

PICTURES = PROJECT_ROOT / "storage" / "assets" / "images"
logger = logging.getLogger(__name__)


def media_file(directory, name):
    if not isinstance(name, str) or not name:
        raise ValueError("A media filename is required")
    root = directory.resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"Missing or invalid media file: {name}")
    return path


@dataclass(frozen=True)
class Bookmark:
    playlist: tuple
    order: tuple
    index: int
    remaining: float


class PictureMode(Mode):
    """Only the mode thread renders and changes slides. Actions queue steps."""

    def __init__(self, context, *, options=None):
        options = settings if options is None else options
        name = options.get("picture_image")
        path = media_file(PICTURES, name)
        data = (json.loads(path.read_text(encoding="utf-8-sig"))
                if path.suffix.lower() == ".json" else {"images": [name]})
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object for the slideshow")
        names = data.get("images")
        if not isinstance(names, list) or not names or not all(
                isinstance(x, str) and x.strip() for x in names):
            raise ValueError("images must be a nonempty list of filenames")
        interval = data.get("interval", 300)
        if type(interval) not in (int, float) or not MIN_PARTIAL_REFRESH_INTERVAL <= interval <= 31536000:
            raise ValueError(f"interval must be {MIN_PARTIAL_REFRESH_INTERVAL} to 31536000 seconds")
        super().__init__(context, update_interval=interval)
        self.sizing = data.get("sizing", "fit")
        self.dither = data.get("dither", True)
        shuffle = data.get("shuffle", False)
        if self.sizing not in SIZING or type(self.dither) is not bool or type(shuffle) is not bool:
            raise ValueError("Invalid sizing, dither or shuffle setting")
        self.playlist = (name, tuple(names), shuffle, interval, self.sizing, self.dither)
        self.order = list(names)
        if shuffle:
            random.shuffle(self.order)
        self.index = 0
        self._steps = 0
        self._shown = None
        self._deadline = math.inf
        self._remaining = None
        self._direction = 1

    def resume(self, saved):
        if saved and saved.playlist == self.playlist:
            self.order = list(saved.order)
            self.index = saved.index
            self._remaining = saved.remaining

    def bookmark(self):
        if self._shown is None or len(self.order) == 1:
            return None
        remaining = max(0, self._deadline - time.monotonic())
        return Bookmark(self.playlist, tuple(self.order), self._shown, remaining)

    def navigate(self, step):
        if len(self.order) < 2:
            return False
        with self._condition:
            self._steps += step
            self.request_update()
        return True

    def _next_render_deadline(self):
        if self._pending_image is not None:
            return math.inf
        return 0 if self._shown is None else self._deadline

    def _next_service_deadline(self):
        # Condition.wait cannot use an infinite timeout for a static picture.
        return time.monotonic() + 86400

    def render(self):
        with self._condition:
            steps, self._steps = self._steps, 0
        if not steps and self._pending_image is None and time.monotonic() >= self._deadline:
            steps = 1
        if steps:
            self._direction = 1 if steps > 0 else -1
            self.index = (self.index + steps) % len(self.order)
            self._remaining = None
        for _ in self.order:
            name = self.order[self.index]
            try:
                return render_image(media_file(PICTURES, name), (self.WIDTH, self.HEIGHT),
                                    sizing=self.sizing, dither=self.dither)
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                logger.warning("Skipping picture %r: %s", name, exc)
                self.index = (self.index + self._direction) % len(self.order)
                self._remaining = None
        raise ValueError("No readable pictures in selection")

    def _attempt_refresh(self, force=False):
        super()._attempt_refresh(force)
        if self._pending_image is not None:
            return
        # Start each interval only after display acceptance. A forced redraw
        # of an unchanged slide should leave its existing deadline intact.
        if len(self.order) > 1 and (self._shown != self.index or
                                    self._deadline <= time.monotonic()):
            delay = self.update_interval if self._remaining is None else self._remaining
            self._deadline = time.monotonic() + delay
        self._remaining = None
        self._shown = self.index
