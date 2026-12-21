
import subprocess
import logging
from threading import Event, RLock, Thread
from events import events
from events.contexts.audio_context import AudioContext
from settings import settings
from config import AUDIO_DIR, AUDIO_DEVICE

logger = logging.getLogger(__name__)

class AudioManager:

    def __init__(self):
        self._playback_lock = RLock()
        self._playback_thread = None
        self._cancel_playback = Event()
        self._closed = False
        self._silence = subprocess.Popen(
            [
                "aplay",
                "-D", AUDIO_DEVICE,
                "-q",
                "-t", "raw",
                "-f", "S16_LE",
                "-r", "44100",
                "-c", "2",
                "/dev/zero"
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        events.update_state(AudioContext.PLAYING, False)
        events.update_state(AudioContext.CURRENT_SOUND, "")
        self._context = AudioContext(self)
        logger.info("Audio Manager initialized.")


    def close(self):

        with self._playback_lock:

            self._closed = True
            self._cancel_playback.set()

            thread = self._playback_thread

        if thread is not None:
            thread.join()

        self._terminate_process(self._silence)

        logger.info("Audio Manager closed.")

    def _start_playback(
        self, source, effects, sound_name, wait=True
    ):
        with self._playback_lock:

            if self._closed:
                return False

            if (
                self._playback_thread is not None
                and self._playback_thread.is_alive()
            ):
                return False

            self._cancel_playback.clear()

            thread = Thread(
                target=self._play_sox,
                args=(source, effects, sound_name),
                name="AudioPlayback"
            )

            self._playback_thread = thread
            thread.start()

        if wait:
            thread.join()

        return True

    @staticmethod
    def _terminate_process(process):

        if process is None:
            return

        if process.poll() is None:
            process.terminate()

            try:
                process.wait(timeout=2)

            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


    def _play_sox(self, source, effects, sound_name):

        sox = None
        aplay = None

        success = False
        stopped = False

        try:
            sox = subprocess.Popen(
                [
                    "sox",
                    *source,
                    "-t", "raw",
                    "-r", "44100",
                    "-c", "2",
                    "-e", "signed-integer",
                    "-b", "16",
                    "-L",
                    "-",
                    *effects
                ],
                stdout=subprocess.PIPE
            )

            aplay = subprocess.Popen(
                [
                    "aplay",
                    "-D", AUDIO_DEVICE,
                    "-q",
                    "-t", "raw",
                    "-f", "S16_LE",
                    "-r", "44100",
                    "-c", "2"
                ],
                stdin=sox.stdout
            )

            sox.stdout.close()
            events.update_state(AudioContext.PLAYING, True)
            events.update_state(AudioContext.CURRENT_SOUND, sound_name)
            events.flag(AudioContext.STARTED, sound_name)
            while not self._cancel_playback.is_set():

                try:
                    aplay.wait(timeout=0.1)
                    break

                except subprocess.TimeoutExpired:
                    continue

            stopped = self._cancel_playback.is_set()

            if not stopped:
                sox_result = sox.wait(timeout=2)

                success = (
                    sox_result == 0
                    and aplay.returncode == 0
                )

        except (OSError, subprocess.SubprocessError) as e:
            print(f"Audio playback failed: {e}")

        finally:
            if sox is not None and sox.stdout is not None:
                sox.stdout.close()

            self._terminate_process(aplay)
            self._terminate_process(sox)

            events.update_state(
                AudioContext.PLAYING, False
            )
            events.update_state(
                AudioContext.CURRENT_SOUND, ""
            )

            if stopped:
                events.flag(
                    AudioContext.STOPPED, sound_name
                )

            elif success:
                events.flag(
                    AudioContext.FINISHED, sound_name
                )

            else:
                events.flag(
                    AudioContext.FAILED, sound_name
                )


    def play_audio(self, filename:str, volume:float | None = None, wait:bool=True):

        file_path = AUDIO_DIR / filename

        if not file_path.is_file():
            print(f"File not found: {file_path}")

            events.flag(
                AudioContext.FAILED, str(filename)
            )

            return False

        if volume is None:
            volume = settings.get("audio_play_default_volume")

        return self._start_playback(
            source=[str(file_path)],
            effects=["vol", str(volume)],
            sound_name=str(filename),
            wait=wait
        )


    def beep(
        self,
        frequency: float | None = None,
        duration: float | None = None,
        volume: float | None = None,
        wait: bool = True
    ):
        if frequency is None:
            frequency = settings.get("audio_beep_default_frequency")
        if duration is None:
            duration = settings.get("audio_beep_default_duration")
        if volume is None:
            volume = settings.get("audio_beep_default_volume")
        
        if frequency <= 0 or duration <= 0:
            raise ValueError(
                "Frequency and duration must be positive."
            )

        return self._start_playback(
            source=["-n"],
            effects=[
                "synth", str(duration),
                "sine", str(frequency),
                "vol", str(volume)
            ],
            sound_name="beep",
            wait=wait
        )

    def play_tracked(self, filename, volume=None):
        with self._playback_lock:
            if self.play_audio(filename, volume=volume, wait=False):
                return self._playback_thread
            return None

    def cancel_tracked(self, worker):
        with self._playback_lock:
            if worker is self._playback_thread:
                return self.stop_sound()
            return False

    def stop_sound(self):

        with self._playback_lock:

            if (
                self._playback_thread is None
                or not self._playback_thread.is_alive()
            ):
                return False

            self._cancel_playback.set()

        return True