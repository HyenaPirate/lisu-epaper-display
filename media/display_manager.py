import logging
import time
from contextlib import contextmanager
from threading import Lock

from PIL import Image, ImageChops
from waveshare_epd import epd7in5_V2
from events import events
from events.contexts.display_context import DisplayContext, RefreshType

from config import (
    DISPLAY_WIDTH,
    DISPLAY_HEIGHT,
    MIN_REFRESH_INTERVAL,
    MIN_PARTIAL_REFRESH_INTERVAL,
    MAX_PARTIAL_REFRESHES,
    SAFETY_MINIMUM
)

logger = logging.getLogger(__name__)


class DisplayManager:

    def __init__(self):

        if SAFETY_MINIMUM <= 0:
            raise ValueError("Safety minimum must be greater then 0.")

        if MAX_PARTIAL_REFRESHES < 1:
            raise ValueError("Partial refresh limit must be at least 1.")

        if MIN_PARTIAL_REFRESH_INTERVAL > MIN_REFRESH_INTERVAL:
            raise ValueError(
                f"Partial refresh interval of {MIN_PARTIAL_REFRESH_INTERVAL} is greater then full refresh interval of {MIN_REFRESH_INTERVAL}. "
                "Check config.")

        if SAFETY_MINIMUM > MIN_PARTIAL_REFRESH_INTERVAL:
            raise ValueError(
                f"Safety minimum of {SAFETY_MINIMUM} is greater then partial refresh interval of {MIN_PARTIAL_REFRESH_INTERVAL}. "
                "Check config.")

        self._epd = epd7in5_V2.EPD()
        self._lock = Lock()

        self._last_refresh = None
        self._last_frame = None
        self._closed = False
        self._last_partial_refresh = None
        self._partial_count = 0

        events.update_state(DisplayContext.BUSY, False)
        events.update_state(DisplayContext.CLOSED, False)
        self._publish_refresh_state()

        self._context = DisplayContext(self)

    def _publish_refresh_state(self):
        events.update_state(
            DisplayContext.FRAME_KNOWN,
            self._last_frame is not None
        )
        events.update_state(
            DisplayContext.PARTIAL_REFRESH_COUNT,
            self._partial_count
        )
        events.update_state(
            DisplayContext.REQUIRES_FULL_REFRESH,
            self._requires_full_refresh()
        )

    @contextmanager
    def _refresh_lifecycle(self, *, partial: bool):
        """Called with the display lock held, after refresh admission checks."""
        events.update_state(DisplayContext.BUSY, True)
        events.flag(
            DisplayContext.PARTIAL_REFRESH_STARTED if partial
            else DisplayContext.FULL_REFRESH_STARTED
        )

        success = False
        try:
            yield
            success = True
        finally:
            if not success:
                # A failed operation may have left the physical frame unknown.
                self._last_frame = None

            self._publish_refresh_state()
            events.update_state(DisplayContext.BUSY, False)

            if not success:
                events.flag(
                    DisplayContext.REFRESH_FAILED,
                    RefreshType.PARTIAL if partial else RefreshType.FULL
                )
            elif partial:
                events.flag(
                    DisplayContext.PARTIAL_REFRESH_COMPLETED,
                    self._partial_count
                )
            else:
                events.flag(DisplayContext.FULL_REFRESH_COMPLETED)

    def _get_last_update(self):

        timestamps = [
            timestamp
            for timestamp in (
                self._last_refresh,
                self._last_partial_refresh
            )
            if timestamp is not None
        ]

        return max(timestamps, default=None)

    def _wait_for_safety(self):

        remaining = self._get_refresh_cooldown(force=True)

        if remaining > 0:

            logger.debug(
                f"Waiting {remaining:.2f}s for display safety"
            )

            time.sleep(remaining)

    def _requires_full_refresh(self) -> bool:
        return (
            self._last_frame is None
            or self._partial_count >= MAX_PARTIAL_REFRESHES
        )

    def requires_full_refresh(self) -> bool:
        with self._lock:
            return self._requires_full_refresh()

    def get_status(self) -> dict:

        with self._lock:

            now = time.monotonic()
            last_update = self._get_last_update()

            return {
                "closed": self._closed,

                "frame_known": self._last_frame is not None,

                "seconds_since_full_refresh": (
                    now - self._last_refresh
                    if self._last_refresh is not None
                    else None
                ),

                "seconds_since_last_update": (
                    now - last_update
                    if last_update is not None
                    else None
                ),

                "partial_refresh_count": self._partial_count,

                "partial_refresh_limit": MAX_PARTIAL_REFRESHES,

                "requires_full_refresh": self._requires_full_refresh()
            }

    def get_refresh_cooldown(self, partial=False, force=False) -> float:

        with self._lock:
            return self._get_refresh_cooldown(partial=partial, force=force)

    def _get_refresh_cooldown(self, *, partial=False, force=False) -> float:
        """Calculate remaining cooldown with the display lock held."""

        now = time.monotonic()
        last_update = self._get_last_update()
        cooldown = 0.0

        if last_update is not None:
            interval = SAFETY_MINIMUM if force else MIN_PARTIAL_REFRESH_INTERVAL
            cooldown = max(0.0, interval - (now - last_update))

        if not force and not partial and self._last_refresh is not None:
            cooldown = max(
                cooldown,
                MIN_REFRESH_INTERVAL - (now - self._last_refresh)
            )

        return cooldown

    def _get_current_frame(self) -> Image.Image | None:
        """Reconstruct the cached frame with the display lock held."""

        if self._last_frame is None:
            return None

        return Image.frombytes(
            "1", (DISPLAY_WIDTH, DISPLAY_HEIGHT), self._last_frame
        )

    def get_current_frame(self) -> Image.Image | None:
        """Return an independent image, or None if the frame is unknown."""

        with self._lock:
            return self._get_current_frame()

    def _prepare_frame(self, image: Image.Image) -> Image.Image:

        if not isinstance(image, Image.Image):
            raise TypeError("Expected a PIL Image")

        expected_size = (DISPLAY_WIDTH, DISPLAY_HEIGHT)

        if image.size != expected_size:
            raise ValueError(
                f"Expected image size {expected_size}, "
                f"got {image.size}"
            )

        return image.convert("1")

    def display_image(self, image: Image.Image, force=False) -> bool:

        return self._update(self._prepare_frame(image), force=force)

    def display_auto(self, image: Image.Image) -> float | None:
        """Display a target frame; return None on success/no change,
        or the remaining cooldown in seconds if the refresh is deferred.
        """

        frame = self._prepare_frame(image)

        with self._lock:

            if self._closed:
                raise RuntimeError("DisplayManager is closed")

            if frame.tobytes() == self._last_frame:
                return None

            if self._requires_full_refresh():
                if self._update_locked(frame):
                    return None
                return self._get_refresh_cooldown()

            current = self._get_current_frame()
            bounds = ImageChops.difference(
                current.convert("L"), frame.convert("L")
            ).getbbox()

            if bounds is None:
                return None

            x1, y1, x2, y2 = bounds

            if self._update_partial_locked(frame, x1, y1, x2 - x1, y2 - y1):
                return None

            return self._get_refresh_cooldown(partial=True)

    def display_partial(
        self,
        image: Image.Image,
        x: int,
        y: int
    ) -> bool:

        if not isinstance(image, Image.Image):
            raise TypeError("Expected a PIL Image")

        if not isinstance(x, int) or not isinstance(y, int):
            raise TypeError("Coordinates must be integers")

        width, height = image.size

        if (
            width <= 0 or height <= 0
            or x < 0 or y < 0
            or x + width > DISPLAY_WIDTH
            or y + height > DISPLAY_HEIGHT
        ):
            raise ValueError("Partial image is outside display bounds")

        patch = image.convert("1")

        with self._lock:

            if self._closed:
                raise RuntimeError("DisplayManager is closed")

            if self._last_frame is None:
                raise RuntimeError(
                    "Full refresh required before partial updates"
                )

            updated = self._get_current_frame()
            updated.paste(patch, (x, y))

            return self._update_partial_locked(updated, x, y, width, height)

    def _update_partial_locked(
        self, updated: Image.Image, x: int, y: int, width: int, height: int
    ) -> bool:
        """Apply a region from a complete target frame with the lock held."""

        updated_data = updated.tobytes()

        # No refresh required if the image is already displayed
        if updated_data == self._last_frame:
            return True

        if self._partial_count >= MAX_PARTIAL_REFRESHES:
            logger.warning("Full refresh required")
            return False

        if self._get_refresh_cooldown(partial=True) > 0:
            return False

        # Align horizontal boundaries to 8 pixels
        x_start = (x // 8) * 8
        x_end = min(
            DISPLAY_WIDTH,
            ((x + width + 7) // 8) * 8
        )

        y_end = y + height

        # Include surrounding pixels affected by alignment
        region = updated.crop(
            (x_start, y, x_end, y_end)
        )

        # Waveshare buffer encoding
        region_buffer = bytes(
            value ^ 0xFF
            for value in region.tobytes()
        )

        with self._refresh_lifecycle(partial=True):
            initialized = False
            attempted = False

            try:
                result = self._epd.init_part()

                if result != 0:
                    raise RuntimeError(
                        "Partial display initialization failed"
                    )

                initialized = True

                # Restore the previous image into the controller's
                # old-image buffer after waking from deep sleep.
                self._epd.send_command(0x10)
                self._epd.send_data2(self._last_frame)

                attempted = True

                self._epd.display_Partial(
                    region_buffer,
                    x_start,
                    y,
                    x_end,
                    y_end
                )

            finally:

                try:
                    if initialized:
                        self._epd.sleep()
                    else:
                        epd7in5_V2.epdconfig.module_exit()

                except Exception:
                    self._last_frame = None
                    logger.exception("Partial refresh shutdown failed")

                    try:
                        epd7in5_V2.epdconfig.module_exit()
                    except Exception:
                        logger.exception("Power cleanup failed")

                    raise

                finally:
                    if attempted:
                        self._last_partial_refresh = time.monotonic()

            # Only save the new frame after a successful refresh
            self._last_frame = updated_data
            self._partial_count += 1

            logger.info(f"Partial refreshes: {self._partial_count}")

        return True

    def maintenance_refresh(self, partial_idle, full_interval, *, manual=False,
                            on_start=None):
        """Decide and redraw atomically. Never queue a stale frame behind a mode."""
        if not self._lock.acquire(blocking=False):
            return "busy"
        try:
            if self._closed:
                return "closed"
            if self._last_frame is None:
                return "unknown_frame"
            now = time.monotonic()
            if manual:
                reason = "manual"
            elif (full_interval and self._last_refresh is not None
                  and now - self._last_refresh >= full_interval):
                reason = "full_interval"
            elif (partial_idle and self._partial_count > 0
                  and self._last_partial_refresh is not None
                  and now - self._last_partial_refresh >= partial_idle):
                reason = "partial_idle"
            else:
                return "not_due"
            if self._get_refresh_cooldown() > 0:
                return "cooldown"
            if on_start:
                on_start(reason)
            # Normal cooldown already passed. Force bypasses duplicate detection
            # and retains the driver's safety delay.
            if not self._update_locked(self._get_current_frame(), force=True):
                return "deferred"
            return reason
        finally:
            self._lock.release()

    def clear(self) -> bool:

        frame = Image.new(
            "1",
            (DISPLAY_WIDTH, DISPLAY_HEIGHT),
            255
        )

        return self._update(frame, clear=True)

    def _update(self, frame: Image.Image, *, clear=False, force=False) -> bool:

        with self._lock:
            return self._update_locked(frame, clear=clear, force=force)

    def _update_locked(self, frame: Image.Image, *, clear=False, force=False) -> bool:
        """Perform a full refresh with the display lock held."""

        frame_data = frame.tobytes()

        if self._closed:
            raise RuntimeError("DisplayManager is closed")

        if not force:

            # Skip identical frames
            if not clear and frame_data == self._last_frame:
                return True

            if self._get_refresh_cooldown() > 0:
                return False

        else:
            self._wait_for_safety()

        with self._refresh_lifecycle(partial=False):
            initialized = False
            attempted = False

            try:
                result = self._epd.init()

                if result != 0:
                    raise RuntimeError("Display initialization failed")

                initialized = True
                attempted = True

                if clear:
                    self._epd.Clear()
                else:
                    buffer = self._epd.getbuffer(frame)
                    self._epd.display(buffer)

            finally:

                try:
                    if initialized:
                        self._epd.sleep()
                    else:
                        epd7in5_V2.epdconfig.module_exit()

                except Exception:
                    self._last_frame = None
                    logger.exception("Display shutdown failed")

                    # Attempt to disable driver power
                    try:
                        epd7in5_V2.epdconfig.module_exit()
                    except Exception:
                        logger.exception("Power cleanup failed")

                    raise

                finally:
                    if attempted:
                        self._last_refresh = time.monotonic()

            self._last_frame = frame_data
            self._partial_count = 0

        return True

    def close(self):

        with self._lock:
            if self._closed:
                return

            self._closed = True
            events.update_state(DisplayContext.CLOSED, True)
