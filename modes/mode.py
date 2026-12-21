import time
from abc import ABC, abstractmethod
from threading import Event, Condition
from config import DISPLAY_WIDTH, DISPLAY_HEIGHT
from PIL import Image
from media.media_context import MediaContext


class Mode(ABC):

    WIDTH = DISPLAY_WIDTH
    HEIGHT = DISPLAY_HEIGHT

    def __init__(
        self,
        context: MediaContext,
        update_interval: float,
    ):
        if update_interval <= 0:
            raise ValueError("Update interval must be positive")

        self.context = context
        self.update_interval = update_interval

        self._condition = Condition()
        self._force_requested = False
        self._update_requested = False

        self._pending_image = None

        self._next_update_at = 0.0
        self._next_refresh_at = float("inf")
        self._on_first_frame = None
        self._first_frame_displayed = False

        self._waiting = False

    # ---------------------
    # ABSTRACT METHODS
    # ---------------------

    @abstractmethod
    def render(self) -> Image.Image:
        pass

    def refresh(self, image: Image.Image) -> float | None:

        display = self.context.display

        # Request a full refresh for the first frame of a new mode.
        if not self._first_frame_displayed:

            if display.display_image(image):
                self._notify_first_frame()
                return None

            return self.retry_after(partial=False)

        return display.display_auto(image)

    # ---------------------
    # EVENTS
    # ---------------------

    def on_wait(self):
        #keep for now, breaks code when removed
        pass

    def on_wait_finish(self):
        #keep for now, breaks code when removed
        pass

    def set_on_first_frame(self, callback):
        self._on_first_frame = callback

    def _notify_first_frame(self):

        if self._first_frame_displayed:
            return

        self._first_frame_displayed = True

        if self._on_first_frame is not None:
            self._on_first_frame()

    def _set_waiting(self, waiting: bool):

        if self._waiting == waiting:
            return

        self._waiting = waiting

        if waiting:
            self.on_wait()
        else:
            self.on_wait_finish()

    # ---------------------
    # COOLDOWN
    # ---------------------

    def retry_after(self, partial=False, force=False) -> float:

        cooldown = self.context.display.get_refresh_cooldown(
            partial=partial, force=force
        )

        if cooldown > 0:
            return cooldown

        # Fallback if rejected for another reason
        return 0.5

    # ---------------------
    # EXECUTION LOOP
    # ---------------------

    def _next_render_deadline(self):
        return self._next_update_at

    def _service_work(self):
        """Handle non-render work in the mode thread."""
        pass

    def _has_service_work(self):
        """Called under the condition lock; must not block."""
        return False

    def _next_service_deadline(self):
        return float("inf")

    def run(self, stop_event: Event):

        try:
            while not stop_event.is_set():

                self._service_work()
                if stop_event.is_set():
                    break
                now = time.monotonic()

                force = self._consume_force_request()
                update = self._consume_update_request()

                # Generate new image
                if force or update or now >= self._next_render_deadline():

                    image = self.render()

                    if self._pending_image is None:
                        self._next_refresh_at = time.monotonic()

                    self._pending_image = image

                    self._next_update_at = (
                        time.monotonic() + self.update_interval
                    )

                if stop_event.is_set():
                    break

                # Attempt refresh
                if force:
                    self._attempt_refresh(force=True)

                elif (
                    self._pending_image is not None
                    and time.monotonic() >= self._next_refresh_at
                ):
                    self._attempt_refresh()

                # Calculate next scheduled action
                next_action = min(
                    self._next_render_deadline(),
                    self._next_refresh_at,
                    self._next_service_deadline(),
                )

                wait_time = max(
                    0.0,
                    next_action - time.monotonic()
                )

                # Wait for deadline, stop signal or forced refresh
                with self._condition:

                    self._condition.wait_for(
                        lambda: (
                            stop_event.is_set()
                            or self._force_requested
                            or self._update_requested
                            or self._has_service_work()
                        ),
                        timeout=wait_time,
                    )

        finally:
            self._set_waiting(False)

    # ---------------------
    # REFRESH HANDLING
    # ---------------------

    def _attempt_refresh(self, force=False):

        if force:

            success = self.context.display.display_image(
                self._pending_image,
                force=True,
            )            

            if success:
                retry_delay = None
                self._notify_first_frame()
            else:
                retry_delay = self.retry_after(partial=False, force=True)

        else:

            retry_delay = self.refresh(
                self._pending_image
            )

        if retry_delay is None:

            self._pending_image = None

            self._next_refresh_at = float("inf")

            self._set_waiting(False)

        else:

            self._next_refresh_at = (
                time.monotonic() + retry_delay
            )

            self._set_waiting(True)

    def request_force_refresh(self):

        with self._condition:
            self._force_requested = True
            self._condition.notify_all()


    def request_update(self):
        """Wake the render loop without forcing a hardware refresh."""
        with self._condition:
            self._update_requested = True
            self._condition.notify_all()

    def _consume_update_request(self):
        with self._condition:
            requested = self._update_requested
            self._update_requested = False
            return requested

    def wake(self):

        with self._condition:
            self._condition.notify_all()


    def _consume_force_request(self) -> bool:

        with self._condition:

            requested = self._force_requested
            self._force_requested = False

            return requested
