"""Run in a separate process with python -m tests.temporary_modes."""
import sys
import time
import threading
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from PIL import Image

sys.modules["media.media_context"] = SimpleNamespace(MediaContext=object)
from modes.mode_manager import ModeManager
from events import events
from settings import settings


def wait(check):
    deadline = time.monotonic() + 3
    while not check():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(.005)


def test(root):
    for name, color in [('normal.png', 'white'), ('special.png', 'black')]:
        Image.new("RGB", (800,480), color).save(root/name)
    (root/'song.mp3').touch()
    frames = []
    audio = Mock()
    display = Mock()
    gate = threading.Event()
    finished = threading.Event()

    def show(image, force=False):
        if not gate.is_set():
            return False
        frames.append((image.getpixel((400,240)), force))
        return True

    def play(name):
        assert frames[-1] == (0, True)
        worker = threading.Thread(target=finished.wait, daemon=True)
        worker.start()
        return worker

    display.display_image.side_effect = show
    display.get_refresh_cooldown.return_value = .02
    audio.play_tracked.side_effect = play
    manager = ModeManager(SimpleNamespace(display=display, audio=audio))
    events.start()
    manager.run()
    special = dict(mode_name='Picture', overrides={'picture_image':'special.png'})
    try:
        gate.set()
        assert manager.set_mode('Picture')
        wait(lambda: len(frames)==1)
        assert events.execute_action('mode_temporary', **special, force_refresh=True,
                                     audio='song.mp3', duration=2)
        wait(lambda: audio.play_tracked.called)
        finished.set()
        wait(lambda: len(frames)==3)
        assert frames == [(255,False),(0,True),(255,True)]
        assert settings.get('picture_image') == 'normal.png'
        assert not manager.restore()
        gate.clear()
        assert manager.temporary(**special,duration=.08)
        time.sleep(.14)
        assert manager.get_status()['temporary']
        gate.set()
        wait(lambda: len(frames)==5)
        assert frames[-2:] == [(0,False),(255,False)]
        manager.temporary(**special,duration=.1)
        wait(lambda: len(frames)==6)
        manager.temporary(**special)
        wait(lambda: len(frames)==7)
        time.sleep(.16)
        assert manager.get_status()['temporary']
        assert manager.restore()
        wait(lambda: len(frames)==8)
        manager.temporary(**special,duration=.09)
        wait(lambda: len(frames)==9)
        assert manager.set_mode('Picture')
        wait(lambda: len(frames)==10)
        time.sleep(.14)
        assert len(frames)==10 and frames[-1]==(255,False)
        audio.play_tracked.side_effect = None
        audio.play_tracked.return_value = None
        manager.temporary(**special,force_refresh=True,audio='song.mp3')
        wait(lambda: len(frames)==12)
        assert frames[-1]==(255,True)
        assert not manager.get_status()['temporary']
        history = root / "storage" / "data" / "last_mode.json"
        assert manager._read_last_mode() == "Picture"
        with patch.dict(settings._overrides, startup_mode="Restore previous"):
            assert manager.startup_mode() == "Picture"
            assert manager.temporary("Calendar", duration=10)
            wait(lambda: manager.get_status()["current_mode"] == "Calendar")
            assert manager._read_last_mode() == "Picture"
            assert manager.restore()
            wait(lambda: manager.get_status()["current_mode"] == "Picture")
            gate.clear()
            assert manager.set_mode("Calendar")
            assert manager._read_last_mode() == "Picture"
            gate.set()
            wait(lambda: manager.get_status()["current_mode"] == "Calendar")
            assert manager._read_last_mode() == "Calendar"
            manager.close()
            manager._last_mode = manager._read_last_mode()
            assert manager.startup_mode() == "Calendar"
            for bad in ('"Removed"', '[]', '{'):
                history.write_text(bad)
                manager._last_mode = manager._read_last_mode()
                assert manager.startup_mode() == "Clock"
            history.unlink()
            assert manager._read_last_mode() is None
        with patch.dict(settings._overrides, startup_mode="Dashboard"):
            assert manager.startup_mode() == "Dashboard"
        print('Temporary and startup mode checks passed')
    finally:
        finished.set()
        manager.close()
        events.stop()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        with patch('modes.mode_manager.PROJECT_ROOT',root), patch('modes.mode_manager.PICTURES',root), patch('modes.picture_mode.PICTURES',root), \
             patch('modes.mode_manager.AUDIO_DIR',root), patch.dict(settings._overrides,picture_image='normal.png'):
            test(root)
