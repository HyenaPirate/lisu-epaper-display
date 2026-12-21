from typing import TYPE_CHECKING

from events import events
from events.contexts.event_context import EventContext
from events.flag import Flag
from events.state import State
from events.action import Action

if TYPE_CHECKING:
    from media.display_manager import DisplayManager

from enum import StrEnum


class RefreshType(StrEnum):
    FULL = "full"
    PARTIAL = "partial"


class DisplayContext(EventContext):
    # Flags
    FULL_REFRESH_STARTED = Flag(
        "display_full_refresh_started", type(None),
        "A full display refresh has started"
    )

    FULL_REFRESH_COMPLETED = Flag(
        "display_full_refresh_completed", type(None),
        "A full display refresh has completed successfully"
    )

    PARTIAL_REFRESH_STARTED = Flag(
        "display_partial_refresh_started", type(None),
        "A partial display refresh has started"
    )

    PARTIAL_REFRESH_COMPLETED = Flag(
        "display_partial_refresh_completed", int,
        "A partial refresh completed; value is the partial refresh count"
    )

    REFRESH_FAILED = Flag(
        "display_refresh_failed",
        RefreshType,
        "Type of refresh that failed"
    )

    # States
    BUSY = State(
        "display_busy", bool,
        "Whether an accepted refresh is in progress, including driver cleanup"
    )

    FRAME_KNOWN = State(
        "display_frame_known", bool,
        "Whether the manager has a valid cached display frame"
    )

    PARTIAL_REFRESH_COUNT = State(
        "display_partial_refresh_count", int,
        "Successful partial refreshes since the last successful full refresh"
    )

    REQUIRES_FULL_REFRESH = State(
        "display_requires_full_refresh", bool,
        "Whether a known frame is missing or the partial refresh limit was reached"
    )

    CLOSED = State(
        "display_closed", bool,
        "Whether the display manager is closed"
    )

    def __init__(self, display_manager: "DisplayManager") -> None:
        super().__init__()

        actions = [
            Action(
                name="display_status",
                function=display_manager.get_status,
                arguments=(),
                description="Get current display status"
            ),
            Action(
                name="display_clear",
                function=display_manager.clear,
                arguments=(),
                description="Clear the display"
            )
        ]

        for action in actions:
            events.register_action(action)
