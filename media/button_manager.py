import logging
import math
import threading
import time
from dataclasses import dataclass

import RPi.GPIO as GPIO

from config import BUTTONS, BUTTON_POLL_INTERVAL, BUTTON_DEBOUNCE_INTERVAL
from events import events
from events.contexts.button_context import ButtonContext, ButtonID

logger = logging.getLogger(__name__)


@dataclass
class ButtonRuntime:
    pin: int
    raw_pressed: bool = False
    raw_since: float = 0.0
    pressed: bool = False
    pressed_at: float | None = None
    held_seconds: int = 0


class ButtonManager:
    def __init__(self):
        if not math.isfinite(BUTTON_POLL_INTERVAL) or BUTTON_POLL_INTERVAL <= 0:
            raise ValueError("Button polling interval must be finite and positive")
        if (not math.isfinite(BUTTON_DEBOUNCE_INTERVAL)
                or BUTTON_DEBOUNCE_INTERVAL < BUTTON_POLL_INTERVAL):
            raise ValueError("Button debounce interval must be finite and at least the polling interval")

        self._buttons = {ButtonID(name): ButtonRuntime(pin) for name, pin in BUTTONS.items()}
        if set(self._buttons) != set(ButtonID):
            raise ValueError("BUTTONS configuration does not match ButtonID")
        self._pins = [button.pin for button in self._buttons.values()]
        if len(set(self._pins)) != len(self._pins):
            raise ValueError("Buttons must have distinct GPIO pins")

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker = None
        self._closed = False

        GPIO.setmode(GPIO.BCM)
        configured = []
        try:
            for pin in self._pins:
                GPIO.setup(pin, GPIO.IN, pull_up_down=GPIO.PUD_UP)
                configured.append(pin)
            self._context = ButtonContext()
            for button_id in self._buttons:
                events.update_state(ButtonContext.PRESSED_STATES[button_id], False)
                events.update_state(ButtonContext.HELD_STATES[button_id], 0)
        except BaseException:
            if configured:
                GPIO.cleanup(configured)
            raise
        logger.info("Button Manager initialized.")

    def start(self) -> bool:
        """Start polling once EventManager and its rules are ready."""
        with self._lock:
            if self._closed:
                return False
            if self._worker is not None and self._worker.is_alive():
                return True
            self._stop_event.clear()
            self._worker = threading.Thread(target=self._run, name="ButtonManager")
            try:
                self._worker.start()
            except BaseException:
                self._worker = None
                raise
        logger.info("Button Manager started.")
        return True

    def _run(self):
        while not self._stop_event.is_set():
            for button_id, button in self._buttons.items():
                if self._stop_event.is_set():
                    return
                raw_pressed = GPIO.input(button.pin) == GPIO.LOW
                self._sample(button_id, button, raw_pressed, time.monotonic())
            self._stop_event.wait(BUTTON_POLL_INTERVAL)

    def _sample(self, button_id, button, raw_pressed, now):
        if raw_pressed != button.raw_pressed:
            button.raw_pressed = raw_pressed
            button.raw_since = now

        if (button.raw_pressed != button.pressed
                and now - button.raw_since >= BUTTON_DEBOUNCE_INTERVAL):
            if button.raw_pressed:
                self._press(button_id, button, button.raw_since)
            else:
                self._release(button_id, button, button.raw_since)

        if button.pressed:
            # While a release is being debounced, do not count time past
            # its candidate edge. If it bounces back, resume normally.
            held_until = now if button.raw_pressed else button.raw_since
            self._publish_held(button_id, button, held_until)

    def _press(self, button_id, button, timestamp):
        button.pressed = True
        button.pressed_at = timestamp
        button.held_seconds = 0
        events.update_state(ButtonContext.HELD_STATES[button_id], 0)
        events.update_state(ButtonContext.PRESSED_STATES[button_id], True)
        events.flag(ButtonContext.CLICKED, button_id)

    def _publish_held(self, button_id, button, timestamp):
        elapsed = max(0, int(timestamp - button.pressed_at))
        # Publish each elapsed second, even if polling was briefly delayed.
        while button.held_seconds < elapsed:
            if self._stop_event.is_set():
                return
            button.held_seconds += 1
            events.update_state(ButtonContext.HELD_STATES[button_id], button.held_seconds)
            events.flag(ButtonContext.HELD, button_id)

    def _release(self, button_id, button, timestamp):
        self._publish_held(button_id, button, timestamp)
        button.pressed = False
        button.pressed_at = None
        # Retain held_seconds until the next press, for release conditions.
        events.update_state(ButtonContext.PRESSED_STATES[button_id], False)
        events.flag(ButtonContext.RELEASED, button_id)

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._stop_event.set()
            if self._worker is not None:
                self._worker.join()
            GPIO.cleanup(self._pins)
        logger.info("Button Manager closed.")
