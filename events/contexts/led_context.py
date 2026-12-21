from events.flag import Flag
from events.state import State
from events.action import Action
from events import events
from events.contexts.event_context import EventContext

from functools import partial
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from media.led_manager import LedManager

from enum import StrEnum

class LedID(StrEnum):
    RED = "ledRed"
    BLUE = "ledBlue"
    LED_1 = "led1"
    LED_2 = "led2"
    LED_3 = "led3"
    LED_4 = "led4"
    LED_5 = "led5"

class LedState(StrEnum):
    OFF = "off"
    ON = "on"
    BLINKING = "blinking"
    FLASHING = "flashing"
    ANIMATED = "animated"

class FullState(StrEnum):
    NONE = "none"
    LOADING = "loading"
    CONNECTED = "connected"


class LedContext(EventContext):

    # FLAGS ----------------------------------------------

    LED_ON = Flag(
        name="led_on",
        value_type=LedID,
        description="An led has been turned ON."
    )

    LED_OFF = Flag(
        name="led_off",
        value_type=LedID,
        description="An led has been turned OFF."
    )

    LED_BLINK = Flag(
        name="led_blink",
        value_type=LedID,
        description="An led has been set to BLINK."
    )

    LED_FLASH = Flag(
        name="led_flash",
        value_type=LedID,
        description="An led has been caused to FLASH."
    )

    LED_ANIMATION = Flag(
        name="led_animation",
        value_type=FullState,
        description="The active LED animation has changed."
    )

    # STATES ----------------------------------------------

    LED_STATE_RED = State(
        name="led_state_red",
        value_type=LedState,
        description="The current state of the red led."
    )

    LED_STATE_BLUE = State(
        name="led_state_blue",
        value_type=LedState,
        description="The current state of the blue led."
    )

    LED_STATE_1 = State(
        name="led_state_1",
        value_type=LedState,
        description="The current state of the leftmost white led."
    )

    LED_STATE_2 = State(
        name="led_state_2",
        value_type=LedState,
        description="The current state of the second left white led."
    )

    LED_STATE_3 = State(
        name="led_state_3",
        value_type=LedState,
        description="The current state of the middle white led."
    )

    LED_STATE_4 = State(
        name="led_state_4",
        value_type=LedState,
        description="The current state of the second right white led."
    )

    LED_STATE_5 = State(
        name="led_state_5",
        value_type=LedState,
        description="The current state of the rightmost white led."
    )

    LED_FULL_STATE = State(
        name="led_animation_state",
        value_type=FullState,
        description="Current state of the whole led instalation as one."
    )

    LED_STATES = {
        LedID.RED: LED_STATE_RED,
        LedID.BLUE: LED_STATE_BLUE,
        LedID.LED_1: LED_STATE_1,
        LedID.LED_2: LED_STATE_2,
        LedID.LED_3: LED_STATE_3,
        LedID.LED_4: LED_STATE_4,
        LedID.LED_5: LED_STATE_5
    }


    def __init__(self, led_manager: "LedManager"):
        super().__init__()

        actions = [
            Action(
                name="led_turn_on",
                function=led_manager.turn_on,
                arguments=("led_id",),
                description="Turn on an individual LED.",
                remote_access=True
            ),
            Action(
                name="led_turn_off",
                function=led_manager.turn_off,
                arguments=("led_id",),
                description="Turn off an individual LED.",
                remote_access=True
            ),
            Action(
                name="led_blink",
                function=led_manager.blink,
                arguments=(
                    "led_id",
                    "on_time",
                    "off_time",
                    "cycles",
                    "start_delay",
                    "wait"
                ),
                description="Make an individual LED blink.",
                remote_access=True
            ),
            Action(
                name="led_flash",
                function=led_manager.flash,
                arguments=("led_id", "duration", "wait"),
                description="Flash an individual LED.",
                remote_access=True
            ),
            Action(
                name="led_all_on",
                function=led_manager.all_on,
                arguments=(),
                description="Turn on all LEDs."
            ),
            Action(
                name="led_all_off",
                function=led_manager.all_off,
                arguments=(),
                description="Turn off all LEDs."
            ),
            Action(
                name="led_animation_loading",
                function=led_manager.start_loading_animation,
                arguments=(),
                description="Start the loading animation."
            ),
            Action(
                name="led_animation_connected",
                function=led_manager.connected_animation,
                arguments=(),
                description="Play the connected animation."
            ),
            Action(
                name="led_animation_stop",
                function=led_manager.stop_animation,
                arguments=(),
                description="Stop the current LED animation."
            )
        ]

        for action in actions:
            events.register_action(action)
