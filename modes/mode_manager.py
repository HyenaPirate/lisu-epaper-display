import threading
import logging
from inspect import signature
from config import AUDIO_DIR, PROJECT_ROOT
from media.maintenance_settings import RESTORE_PREVIOUS
from storage.file_manager import FileManager
from settings import settings
from .picture_mode import PictureMode, PICTURES, media_file
from .mode_session import ModeSession

from media.media_context import MediaContext

from .clock_mode import ClockMode
from .calendar_mode import CalendarMode
from .offline_dashboard_mode import OfflineDashboardMode
from .dashboard_mode import DashboardMode
from .weather_mode import WeatherMode

from events import events
from events.contexts.mode_context import ModeContext


logger = logging.getLogger(__name__)


class ModeManager:

    def __init__(self, context: MediaContext):

        self.context = context

        self.modes = {
            "Clock": ClockMode,
            "Calendar": CalendarMode,
            "Picture": PictureMode,
            "Dashboard": DashboardMode,
            "OfflineDashboard": OfflineDashboardMode,
            "Weather": WeatherMode,
        }

        self._history_path = PROJECT_ROOT / "storage" / "data" / "last_mode.json"
        self._last_mode = self._read_last_mode()
        self._picture_bookmark = None
        self._session = None
        self._force_next = False
        self.current_mode = None
        self.requested_mode = None
        self._active_mode = None

        self._stop_event = None
        self._condition = threading.Condition()
        self._closed = False
        self._active_mode_name = None
        self._mode_ready = False

        self._thread = threading.Thread(
            target=self._run,
            daemon=True,
            name="ModeManager",
        )

        self._publish_state()

        self._context = ModeContext(self)

    # ---------------------
    # EVENT HANDLING
    # ---------------------

    def _publish_state(self):

        events.update_state(
            ModeContext.CURRENT_MODE,
            self.current_mode or ModeContext.NO_MODE
        )

        events.update_state(
            ModeContext.REQUESTED_MODE,
            self.requested_mode or ModeContext.NO_MODE
        )

        events.update_state(
            ModeContext.CLOSED,
            self._closed
        )

        events.update_state(
            ModeContext.SWITCHING,
            self._is_switching()
        )

    # ---------------------
    # PUBLIC METHODS
    # ---------------------

    def run(self):

        self._thread.start()

        logger.info("ModeManager started")

    def get_status(self) -> dict:

        with self._condition:

            return {
                "available_modes": list(self.modes),
                "temporary": self._session is not None,
                "return_mode": self._session.previous if self._session else None,
                "current_mode": self.current_mode,
                "requested_mode": self.requested_mode,
                "switching": self._is_switching(),
                "closed": self._closed
            }

    def _read_last_mode(self):
        try:
            name = FileManager.load_json(self._history_path)
        except FileNotFoundError:
            return None
        except (OSError, ValueError, RecursionError):
            logger.warning("Cannot read saved startup mode, ignoring it")
            return None
        return name if isinstance(name, str) and name in self.modes else None

    def startup_mode(self):
        selected = settings.get("startup_mode")
        if selected == RESTORE_PREVIOUS:
            return self._last_mode or "Clock"
        return selected

    def _remember_mode(self, name):
        if self._last_mode == name:
            return
        try:
            FileManager.save_json(self._history_path, name)
        except OSError:
            logger.warning("Could not save last mode", exc_info=True)
        else:
            self._last_mode = name

    def set_mode(self, mode_name: str) -> bool:
        return self._request_mode(mode_name, False)

    def apply_mode(self, mode_name: str) -> bool:
        # Explicit Apply must rebuild fonts and intervals even in the current mode.
        return self._request_mode(mode_name, True)

    def _request_mode(self, mode_name: str, restart: bool) -> bool:

        with self._condition:

            if self._closed:
                return False

            if mode_name not in self.modes:

                logger.warning(
                    f"Unknown mode: {mode_name}"
                )

                events.flag(
                    ModeContext.REQUEST_REJECTED,
                    mode_name
                )

                return False

            if not restart and self._session is None and mode_name == self.requested_mode:
                return True
            self._discard_session()
            self._picture_bookmark = None
            self._transition(mode_name)
            return True

    def temporary(self, mode_name: str, duration: float | None = None,
                  force_refresh: bool = False, overrides: dict | None = None,
                  audio: str | None = None) -> bool:
        if type(force_refresh) is not bool:
            raise TypeError("force_refresh must be a boolean")
        if duration is not None and (
            type(duration) not in (int, float)
            or not 0 < duration <= threading.TIMEOUT_MAX
        ):
            raise ValueError("Invalid duration in seconds")
        if overrides is not None and not isinstance(overrides, dict):
            raise TypeError("Expected a dictionary of temporary settings")
        if mode_name not in self.modes:
            events.flag(ModeContext.REQUEST_REJECTED, mode_name)
            return False
        options = settings.prepare(overrides or {}, save=False)
        if mode_name == "Picture":
            media_file(PICTURES, options["picture_image"])
        if audio is not None:
            media_file(AUDIO_DIR, audio)

        with self._condition:
            if self._closed:
                return False
            previous = self._session.previous if self._session else self.requested_mode
            self._discard_session()
            session = ModeSession(previous, options, force_refresh, duration, audio)
            self._session = session
            self._transition(mode_name, force_refresh)
            self._arm_timer(session, 300, activation=True)
            return True

    def _transition(self, target, force=False):
        self._force_next = force
        self.requested_mode = target
        self._signal_stop()
        self._publish_state()
        if target is not None:
            events.flag(ModeContext.REQUESTED, target)
        self._condition.notify_all()

    def _discard_session(self):
        session, self._session = self._session, None
        if session is not None:
            if session.timer:
                session.timer.cancel()
            if session.playback:
                self.context.audio.cancel_tracked(session.playback)

    def restore(self) -> bool:
        with self._condition:
            if self._session is None:
                return False
            session = self._session
            self._discard_session()
            self._transition(session.previous, session.force_refresh)
            return True

    def _arm_timer(self, session, seconds, *, activation=False):
        def expire():
            with self._condition:
                if self._session is session and session.timer is timer:
                    if activation:
                        logger.warning("Temporary mode activation timed out")
                    self.restore()

        timer = threading.Timer(seconds, expire)
        timer.daemon = True
        session.timer = timer
        timer.start()

    def _activate_session(self, session):
        session.timer.cancel()
        session.timer = None
        if session.duration is not None:
            self._arm_timer(session, session.duration)
        if session.audio is None:
            return

        play = self.context.audio.play_tracked
        # Keep compatibility with the original single-argument play_tracked.
        if "volume" in signature(play).parameters:
            worker = play(session.audio, volume=session.options["audio_play_default_volume"])
        else:
            worker = play(session.audio)
        if worker is None:
            logger.warning("Playback rejected, restoring previous mode")
            self.restore()
            return
        session.playback = worker

        def on_completion():
            worker.join()
            with self._condition:
                if self._session is session:
                    self.restore()

        threading.Thread(target=on_completion, name="ModeAudio", daemon=True).start()

    def stop_mode(self) -> bool:

        with self._condition:

            if self._closed:
                return False

            self._discard_session()
            self._picture_bookmark = None
            self._force_next = False
            self.requested_mode = None

            self._signal_stop()

            self._publish_state()

            self._condition.notify_all()

            return True

    def close(self):

        with self._condition:

            if self._closed:
                return

            self._closed = True
            self._discard_session()
            self._picture_bookmark = None
            self._force_next = False
            self.requested_mode = None

            self._signal_stop()

            self._publish_state()

            self._condition.notify_all()

        if self._thread.is_alive():
            self._thread.join()

        logger.info("ModeManager closed")

    def handle_dashboard_message(self, kind: str, payload: dict) -> bool:
        """Hand off an MQTT message to the current dashboard, without rendering."""
        with self._condition:
            if (
                self._closed
                or self.requested_mode != "Dashboard"
                or self._active_mode_name != "Dashboard"
                or not isinstance(self._active_mode, DashboardMode)
                or self._stop_event is None
                or self._stop_event.is_set()
            ):
                return False
            return self._active_mode.receive_message(kind, payload)

    def _navigate_picture(self, step):
        with self._condition:
            if (self._closed or not isinstance(self._active_mode, PictureMode)
                    or self._stop_event is None or self._stop_event.is_set()):
                return False
            return self._active_mode.navigate(step)

    def picture_next(self) -> bool:
        return self._navigate_picture(1)

    def picture_previous(self) -> bool:
        return self._navigate_picture(-1)

    def force_refresh(self) -> bool:

        with self._condition:

            if (
                self._closed
                or self._active_mode is None
                or self._active_mode_name != self.requested_mode
                or self._stop_event is None
                or self._stop_event.is_set()
            ):

                logger.warning(
                    "No active mode available for forced refresh"
                )

                return False

            self._active_mode.request_force_refresh()

            logger.info(
                f"Forced refresh requested: {self._active_mode_name}"
            )

            events.flag(
                ModeContext.FORCE_REFRESH_REQUESTED,
                self._active_mode_name
            )

            return True

    # ---------------------
    # EXECUTION THREAD
    # ---------------------

    def _run(self):

        while True:

            with self._condition:

                self._condition.wait_for(
                    lambda:
                        self._closed
                        or self.requested_mode is not None
                )

                if self._closed:
                    return

                mode_name = self.requested_mode
                session = self._session
                force, self._force_next = self._force_next, False

                self._stop_event = threading.Event()
                self._active_mode_name = mode_name
                self._mode_ready = False

                stop_event = self._stop_event

                self._publish_state()

            started = False
            failed = False

            try:

                logger.info(
                    f"Initializing mode: {mode_name}"
                )

                mode = self.modes[mode_name](
                    context=self.context,
                    options=session.options if session else None,
                )
                if force:
                    mode.request_force_refresh()

                mode.set_on_first_frame(
                    lambda: self._on_mode_activated(
                        mode_name,
                        stop_event
                    )
                )

                with self._condition:

                    if (
                        self._closed
                        or stop_event.is_set()
                        or self.requested_mode != mode_name
                    ):
                        continue

                    if session is None and isinstance(mode, PictureMode):
                        mode.resume(self._picture_bookmark)
                        self._picture_bookmark = None
                    self._active_mode = mode

                    started = True

                    events.flag(
                        ModeContext.STARTED,
                        mode_name
                    )

                logger.info(
                    f"Starting mode: {mode_name}"
                )

                mode.run(stop_event)

            except Exception:

                failed = True

                logger.exception(
                    f"Mode failed: {mode_name}"
                )

            finally:

                with self._condition:

                    if (session is None and self._session is not None
                            and self._session.previous == "Picture"
                            and isinstance(self._active_mode, PictureMode)):
                        self._picture_bookmark = self._active_mode.bookmark()
                    self._stop_event = None
                    self._active_mode = None
                    self._active_mode_name = None
                    self._mode_ready = False

                    if (
                        self.requested_mode == mode_name
                        and not stop_event.is_set()
                    ):
                        if session is not None and self._session is session:
                            self.restore()
                        else:
                            self.requested_mode = None

                    if self.requested_mode is None:
                        self.current_mode = None

                    self._publish_state()

                    if failed:
                        events.flag(
                            ModeContext.FAILED,
                            mode_name
                        )

                    if started:

                        logger.info(
                            f"Stopped mode: {mode_name}"
                        )

                        events.flag(
                            ModeContext.STOPPED,
                            mode_name
                        )

    # ---------------------
    # INTERNAL METHODS
    # ---------------------

    def _signal_stop(self):

        if self._stop_event is not None:
            self._stop_event.set()

        if self._active_mode is not None:
            self._active_mode.wake()

    def _is_switching(self) -> bool:

        if self.requested_mode is None:
            return self._stop_event is not None

        return (
            self.current_mode != self.requested_mode
            or not self._mode_ready
            or (
                self._stop_event is not None
                and self._stop_event.is_set()
            )
        )

    def _on_mode_activated(self, mode_name, stop_event):

        with self._condition:

            if (
                stop_event.is_set()
                or self._stop_event is not stop_event
                or self._closed
                or self.requested_mode is None
            ):
                return

            # Only a successful first frame can change the next boot target.
            if self._session is None:
                self._remember_mode(mode_name)
            self.current_mode = mode_name
            self._mode_ready = True

            self._publish_state()

            if (
                self.requested_mode == mode_name
                and not stop_event.is_set()
            ):
                events.flag(
                    ModeContext.ACTIVATED,
                    mode_name
                )

                logger.info(
                    f"Mode activated: {mode_name}"
                )

                if self._session is not None:
                    self._activate_session(self._session)
