from events.flag import Flag
from events.state import State
from events.action import Action
from events import events
from events.contexts.event_context import EventContext

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from media.audio_manager import AudioManager

class AudioContext(EventContext):

    STARTED = Flag(
        name="audio_start",
        value_type=str,
        description="Audio playback started"
    )

    FINISHED = Flag(
        name="audio_end",
        value_type=str,
        description="Audio playback finished"
    )

    STOPPED = Flag(
        name="audio_stopped",
        value_type=str,
        description="Audio playback was interrupted"
    )

    FAILED = Flag(
        name="audio_failed",
        value_type=str,
        description="Audio playback failed"
    )

    PLAYING = State(
        name="audio_playing",
        value_type=bool,
        description="Whether audio is currently playing"
    )

    CURRENT_SOUND = State(
        name="audio_current_sound",
        value_type=str,
        description="Currently playing sound"
    )

    def __init__(self, audio_manager: "AudioManager"):
        super().__init__()

        def play(filename: str, volume: float | None = None, wait: bool = True):
            from config import AUDIO_DIR
            from storage.media_store import Store
            Store(AUDIO_DIR.parent).path("audio/" + filename)
            if volume is not None and not 0 <= volume <= 1:
                raise ValueError("Volume must be between 0 and 1")
            return audio_manager.play_audio(filename, volume=volume, wait=wait)

        events.register_action(Action(
            name="audio_play_sound",
            function=play,
            remote_access=True,
            arguments=("filename", "volume", "wait"),
            description="Play an audio file."
        ))

        events.register_action(Action(
            name="audio_stop_sound",
            function=audio_manager.stop_sound,
            remote_access=True,
            description="Stop current audio playback."
        ))

        events.register_action(Action(
            name="audio_beep",
            function=audio_manager.beep,
            arguments=("frequency", "duration", "volume", "wait"),
            description="Generate an audible beep.",
            remote_access=True
        ))
