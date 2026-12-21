from dataclasses import dataclass
from threading import Thread, Timer


@dataclass(eq=False)
class ModeSession:
    previous: str | None
    options: dict
    force_refresh: bool
    duration: float | None
    audio: str | None
    timer: Timer | None = None
    playback: Thread | None = None
