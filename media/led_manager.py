
import threading
import time
import logging
from concurrent.futures import Future
from dataclasses import dataclass

import RPi.GPIO as GPIO

from config import LEDS
from settings import settings

from events import events
from events.contexts.led_context import (
    LedContext,
    LedID,
    LedState,
    FullState
)


logger = logging.getLogger(__name__)


@dataclass
class LedRuntime:
    pin: int

    mode: LedState = LedState.OFF
    is_on: bool = False

    on_time: float = 0.5
    off_time: float = 0.5
    next_change: float = 0.0

    pulses_remaining: int | None = None
    completion: Future | None = None


class LedManager:

    def __init__(self):

        self._leds = {
            LedID(name): LedRuntime(pin)
            for name, pin in LEDS.items()
        }

        if set(self._leds) != set(LedID):
            raise ValueError(
                "LEDS configuration does not match LedID."
            )

        self._pins = list(LEDS.values())

        GPIO.setmode(GPIO.BCM)

        GPIO.setup(
            self._pins,
            GPIO.OUT,
            initial=GPIO.LOW
        )

        self._lock = threading.RLock()
        self._wakeup = threading.Event()
        self._closed = False

        self._animation = FullState.NONE

        self._initialize_states()

        self._worker = threading.Thread(
            target=self._run,
            daemon=True
        )
        self._worker.start()
        self._context = LedContext(self)
        logger.info("LED Manager initialized.")

    # ---------------------
    # INITIALIZATION
    # ---------------------

    def _initialize_states(self):

        for led_id in self._leds:
            events.update_state(
                LedContext.LED_STATES[led_id],
                LedState.OFF
            )

        events.update_state(
            LedContext.LED_FULL_STATE,
            FullState.NONE
        )

    def _complete_operation(self, led, success: bool):

        completion = led.completion
        led.completion = None

        if completion is not None and not completion.done():
            completion.set_result(success)

    # ---------------------
    # PUBLIC API
    # ---------------------

    def turn_on(self, led_id: str):

        led_id = LedID(led_id)

        with self._lock:
            self._check_open()
            if self._leds[led_id].mode == LedState.ON:
                return
            self._interrupt_animation(led_id)

            self._set_static(
                led_id,
                LedState.ON
            )

            events.flag(
                LedContext.LED_ON,
                led_id
            )

            self._wakeup.set()

    def turn_off(self, led_id: str):

        led_id = LedID(led_id)

        with self._lock:
            self._check_open()
            if self._leds[led_id].mode == LedState.OFF:
                return
            self._interrupt_animation(led_id)

            self._set_static(
                led_id,
                LedState.OFF
            )

            events.flag(
                LedContext.LED_OFF,
                led_id
            )

            self._wakeup.set()

    def blink(
        self,
        led_id: str,
        on_time: float | None = None,
        off_time: float | None = None,
        cycles: int | None = None,
        start_delay: float | None = None,
        wait: bool = True
    ):

        led_id = LedID(led_id)

        if on_time is None:
            on_time = settings.get("led_blink_default_interval_on")

        if off_time is None:
            off_time = settings.get("led_blink_default_interval_off")

        if start_delay is None:
            start_delay = settings.get("led_blink_default_start_delay")

        if on_time <= 0 or off_time <= 0:
            raise ValueError(
                "Blink times must be positive."
            )

        if start_delay < 0:
            raise ValueError(
                "Start delay cannot be negative."
            )

        if cycles is not None and cycles < 1:
            raise ValueError(
                "Cycles must be positive."
            )

        with self._lock:
            self._check_open()

            self._interrupt_animation(led_id)

            self._configure_blink(
                led_id=led_id,
                mode=LedState.BLINKING,
                on_time=on_time,
                off_time=off_time,
                cycles=cycles,
                start_delay=start_delay
            )

            completion = None

            if cycles is not None:
                completion = Future()
                self._leds[led_id].completion = completion

            events.flag(
                LedContext.LED_BLINK,
                led_id
            )

            self._wakeup.set()

        if wait and completion is not None:
            return completion.result()

        return True

    def flash(
        self,
        led_id: str,
        duration: float | None = None,
        wait: bool = True
    ):

        led_id = LedID(led_id)

        if duration is None:
            duration = settings.get("led_flash_default_length")

        if duration <= 0:
            raise ValueError(
                "Flash duration must be positive."
            )

        with self._lock:
            self._check_open()

            self._interrupt_animation(led_id)

            self._configure_blink(
                led_id=led_id,
                mode=LedState.FLASHING,
                on_time=duration,
                off_time=0.5,
                cycles=1
            )

            completion = Future()
            self._leds[led_id].completion = completion

            events.flag(
                LedContext.LED_FLASH,
                led_id
            )

            self._wakeup.set()

        if wait:
            return completion.result()

        return True

    def all_on(self):

        with self._lock:
            self._check_open()
            self._stop_animation()

            for led_id in self._leds:
                self.turn_on(led_id)

    def all_off(self):

        with self._lock:
            self._check_open()
            self._stop_animation()

            for led_id in self._leds:
                self.turn_off(led_id)

    # ---------------------
    # ANIMATIONS
    # ---------------------

    def start_loading_animation(self):

        leds = [
            LedID.LED_1,
            LedID.LED_2,
            LedID.LED_3,
            LedID.LED_4,
            LedID.LED_5
        ]

        step = settings.get("led_loading_animation_interval")
        cycle = len(leds) * step

        with self._lock:
            self._check_open()

            if self._animation == FullState.LOADING:
                return

            self._stop_animation()

            now = time.monotonic()

            for index, led_id in enumerate(leds):

                self._configure_blink(
                    led_id=led_id,
                    mode=LedState.ANIMATED,
                    on_time=step,
                    off_time=cycle - step,
                    start_delay=index * step,
                    now=now
                )

            self._set_animation(
                FullState.LOADING
            )

            self._wakeup.set()

    def connected_animation(self):

        on_time = settings.get("led_connected_animation_interval_on")
        off_time = settings.get("led_connected_animation_interval_off")
        cycles = settings.get("led_connected_animation_cycles")

        with self._lock:
            self._check_open()
            self._stop_animation()

            now = time.monotonic()

            for led_id in self._leds:

                self._configure_blink(
                    led_id=led_id,
                    mode=LedState.ANIMATED,
                    on_time=on_time,
                    off_time=off_time,
                    cycles=cycles,
                    now=now
                )

            self._set_animation(
                FullState.CONNECTED
            )

            self._wakeup.set()

    def stop_animation(self):

        with self._lock:
            self._check_open()

            self._stop_animation()
            self._wakeup.set()

    def stop_loading_animation(self):

        with self._lock:
            self._check_open()

            if self._animation == FullState.LOADING:
                self._stop_animation()
                self._wakeup.set()

    # ---------------------
    # STATE MANAGEMENT
    # ---------------------

    def _set_mode(self, led_id, mode):

        led = self._leds[led_id]

        if led.mode == mode:
            return

        led.mode = mode

        events.update_state(
            LedContext.LED_STATES[led_id],
            mode
        )

    def _set_animation(self, animation):

        if self._animation == animation:
            return

        self._animation = animation

        events.update_state(
            LedContext.LED_FULL_STATE,
            animation
        )

        events.flag(
            LedContext.LED_ANIMATION,
            animation
        )

    def _stop_animation(self):

        if self._animation == FullState.NONE:
            return

        for led_id, led in self._leds.items():

            if led.mode == LedState.ANIMATED:

                self._set_static(
                    led_id,
                    LedState.OFF
                )

        self._set_animation(FullState.NONE)

    def _interrupt_animation(self, led_id):

        if self._leds[led_id].mode == LedState.ANIMATED:
            self._stop_animation()

    def _check_animation_finished(self):

        if self._animation == FullState.NONE:
            return

        if not any(
            led.mode == LedState.ANIMATED
            for led in self._leds.values()
        ):
            self._set_animation(FullState.NONE)

    # ---------------------
    # INTERNAL METHODS
    # ---------------------

    def _check_open(self):

        if self._closed:
            raise RuntimeError(
                "LED Manager is closed."
            )

    def _output(self, led, value):

        GPIO.output(
            led.pin,
            GPIO.HIGH if value else GPIO.LOW
        )

        led.is_on = value

    def _set_static(self, led_id, mode, completed=False):

        led = self._leds[led_id]

        self._output(
            led,
            mode == LedState.ON
        )

        led.pulses_remaining = None
        led.next_change = 0.0

        self._set_mode(led_id, mode)

        self._complete_operation(led, completed)

    def _configure_blink(
        self,
        led_id,
        mode,
        on_time,
        off_time,
        cycles=None,
        start_delay=0.0,
        now=None
    ):

        led = self._leds[led_id]
        self._complete_operation(led, False)

        led.on_time = on_time
        led.off_time = off_time
        led.pulses_remaining = cycles

        if now is None:
            now = time.monotonic()

        if start_delay > 0:

            self._output(led, False)
            led.next_change = now + start_delay

        else:

            self._output(led, True)
            led.next_change = now + on_time

        self._set_mode(led_id, mode)

    # ---------------------
    # WORKER
    # ---------------------

    def _run(self):

        while True:

            with self._lock:

                if self._closed:
                    return

                now = time.monotonic()
                next_wait = None

                for led_id, led in self._leds.items():

                    if led.mode not in (
                        LedState.BLINKING,
                        LedState.FLASHING,
                        LedState.ANIMATED
                    ):
                        continue

                    if now >= led.next_change:

                        if led.is_on:

                            self._output(led, False)

                            if led.pulses_remaining is not None:

                                led.pulses_remaining -= 1

                                if led.pulses_remaining == 0:

                                    previous_mode = led.mode

                                    self._set_static(
                                        led_id,
                                        LedState.OFF,
                                        completed=True
                                    )

                                    if previous_mode != LedState.ANIMATED:
                                        events.flag(
                                            LedContext.LED_OFF,
                                            led_id
                                        )

                                    continue

                            led.next_change = now + led.off_time

                        else:

                            self._output(led, True)

                            led.next_change = now + led.on_time

                    remaining = max(
                        0.0,
                        led.next_change - time.monotonic()
                    )

                    if next_wait is None:
                        next_wait = remaining
                    else:
                        next_wait = min(
                            next_wait,
                            remaining
                        )

                self._check_animation_finished()

                self._wakeup.clear()

            self._wakeup.wait(
                timeout=next_wait
            )

    # ---------------------
    # CLEANUP
    # ---------------------

    def close(self):

        with self._lock:

            if self._closed:
                return

            self._stop_animation()

            for led_id in self._leds:

                self._set_static(
                    led_id,
                    LedState.OFF
                )

            self._closed = True
            self._wakeup.set()

        self._worker.join()

        GPIO.cleanup(self._pins)

        logger.info("LED Manager closed.")
