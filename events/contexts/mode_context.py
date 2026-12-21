from typing import TYPE_CHECKING

from events import events
from events.contexts.event_context import EventContext
from events.flag import Flag
from events.state import State
from events.action import Action

if TYPE_CHECKING:
    from modes.mode_manager import ModeManager


class ModeContext(EventContext):

    NO_MODE = ""

    # ---------------------
    # FLAGS
    # ---------------------

    DASHBOARD_READY = Flag(
        "dashboard_ready", str,
        "Dashboard is ready for its configuration and data; value is the session ID"
    )

    ACTIVATED = Flag(
        "mode_activated", str,
        "A mode has successfully displayed its first frame"
    )

    REQUESTED = Flag(
        "mode_requested", str,
        "A mode has been requested"
    )

    STARTED = Flag(
        "mode_started", str,
        "A mode has started execution"
    )

    STOPPED = Flag(
        "mode_stopped", str,
        "A mode has stopped execution"
    )

    FAILED = Flag(
        "mode_failed", str,
        "Mode initialization or execution failed"
    )

    REQUEST_REJECTED = Flag(
        "mode_request_rejected", str,
        "An unknown mode was requested"
    )

    FORCE_REFRESH_REQUESTED = Flag(
        "mode_force_refresh_requested", str,
        "A forced refresh has been requested"
    )

    # ---------------------
    # STATES
    # ---------------------

    CURRENT_MODE = State(
        "mode_current", str,
        "Currently active mode; empty if none"
    )

    REQUESTED_MODE = State(
        "mode_requested_name", str,
        "Currently requested mode; empty if none"
    )

    CLOSED = State(
        "mode_manager_closed", bool,
        "Whether the mode manager is closed"
    )

    SWITCHING = State(
        "mode_switching", bool,
        "Whether a mode transition is in progress"
    )

    # ---------------------
    # ACTIONS
    # ---------------------

    def __init__(self, mode_manager: "ModeManager") -> None:
        super().__init__()

        actions = [
            Action(name="picture_next", function=mode_manager.picture_next,
                   description="Advance the active slideshow", remote_access=True),
            Action(name="picture_previous", function=mode_manager.picture_previous,
                   description="Go back one slide", remote_access=True),
            Action(
                name="mode_temporary",
                function=mode_manager.temporary,
                arguments=("mode_name", "duration", "force_refresh", "overrides", "audio"),
                description="Show a temporary mode until restored, duration expires or audio ends",
                remote_access=True
            ),
            Action(
                name="mode_restore",
                function=mode_manager.restore,
                description="End the temporary mode and return to the normal selection",
                remote_access=True
            ),
            Action(
                name="mode_set",
                function=mode_manager.set_mode,
                arguments=("mode_name",),
                description="Switch to the specified mode",
                remote_access=True
            ),
            Action(
                name="mode_stop",
                function=mode_manager.stop_mode,
                arguments=(),
                description="Stop the currently active mode"
            ),
            Action(
                name="mode_status",
                function=mode_manager.get_status,
                arguments=(),
                description="Get mode manager status",
                remote_access=True
            ),
            Action(
                name="mode_force_refresh",
                function=mode_manager.force_refresh,
                arguments=(),
                description="Force a refresh of the active mode"
            )
        ]

        for action in actions:
            events.register_action(action)
