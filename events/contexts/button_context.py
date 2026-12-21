from enum import StrEnum

from events.flag import Flag
from events.state import State
from events.contexts.event_context import EventContext


class ButtonID(StrEnum):
    BUTTON_1 = "button1"
    BUTTON_2 = "button2"
    BUTTON_3 = "button3"
    BUTTON_4 = "button4"


class ButtonContext(EventContext):
    CLICKED = Flag("button_clicked", ButtonID, "A button has been pressed.")
    HELD = Flag("button_held", ButtonID, "Another full second of holding a button has elapsed.")
    RELEASED = Flag("button_released", ButtonID, "A button has been released.")

    PRESSED_1 = State("button_1_pressed", bool, "Button 1 is pressed.")
    PRESSED_2 = State("button_2_pressed", bool, "Button 2 is pressed.")
    PRESSED_3 = State("button_3_pressed", bool, "Button 3 is pressed.")
    PRESSED_4 = State("button_4_pressed", bool, "Button 4 is pressed.")

    HELD_SECONDS_1 = State("button_1_held_seconds", int, "Completed seconds of the current or last press of button 1.")
    HELD_SECONDS_2 = State("button_2_held_seconds", int, "Completed seconds of the current or last press of button 2.")
    HELD_SECONDS_3 = State("button_3_held_seconds", int, "Completed seconds of the current or last press of button 3.")
    HELD_SECONDS_4 = State("button_4_held_seconds", int, "Completed seconds of the current or last press of button 4.")

    PRESSED_STATES = {
        ButtonID.BUTTON_1: PRESSED_1,
        ButtonID.BUTTON_2: PRESSED_2,
        ButtonID.BUTTON_3: PRESSED_3,
        ButtonID.BUTTON_4: PRESSED_4,
    }
    HELD_STATES = {
        ButtonID.BUTTON_1: HELD_SECONDS_1,
        ButtonID.BUTTON_2: HELD_SECONDS_2,
        ButtonID.BUTTON_3: HELD_SECONDS_3,
        ButtonID.BUTTON_4: HELD_SECONDS_4,
    }
