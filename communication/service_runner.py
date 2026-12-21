"""Small systemd entry point. Keep imports independent of the display app."""
import json
import logging
import os
from pathlib import Path
import sys
import time
import traceback

ROOT = Path(os.environ.get("EPAPER_HOME",Path(__file__).resolve().parents[1]))
SAFE = ROOT / "storage" / "data" / "epaper.safe"
BOOT_FLAGS = (Path("/boot/firmware/EPAPER_OFF.txt"), Path("/boot/EPAPER_OFF.txt"))
RUNTIME = Path(os.environ.get("RUNTIME_DIRECTORY", "/run/epaper-display"))
ERROR = RUNTIME / "exception.txt"
HISTORY = RUNTIME / "failures.json"


def disabled():
    return SAFE.exists() or any(path.exists() for path in BOOT_FLAGS)


def describe(exc):
    # Avoid displaying raw payloads, network credentials or file contents.
    frames = traceback.extract_tb(exc.__traceback__)
    location = ""
    if frames:
        last = frames[-1]
        location = f"{Path(last.filename).name}:{last.lineno}"
    if isinstance(exc, SyntaxError):
        location = f"{Path(exc.filename or 'module').name}:{exc.lineno}"
    if isinstance(exc, ModuleNotFoundError) and exc.name:
        location = f"missing module {exc.name}"
    return f"{type(exc).__name__}  {location}"[:105]


class ModeErrors(logging.Handler):
    """Keep the original cause of a startup mode failure for the error page."""
    reason = None

    def emit(self, record):
        if record.exc_info and record.exc_info[1] and record.name == "modes.mode_manager":
            self.reason = describe(record.exc_info[1])


def run():
    if disabled():
        print("E-paper startup disabled", flush=True)
        return
    ERROR.unlink(missing_ok=True)
    os.environ["EPAPER_HEADLESS"] = "1"
    errors = ModeErrors(level=logging.ERROR)
    try:
        from main import main
        logging.getLogger().addHandler(errors)
        main()
    except Exception as exc:
        try:
            ERROR.write_text(errors.reason or describe(exc), encoding="utf-8")
        except OSError:
            traceback.print_exc()
        raise
    finally:
        logging.getLogger().removeHandler(errors)


def error_page(reason):
    import textwrap
    from PIL import Image, ImageDraw, ImageFont
    page = Image.new("1", (800, 480), 255)
    pen = ImageDraw.Draw(page)

    def label(x, y, text, size, *, bold=False, ink=0):
        face = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
        font = ImageFont.truetype(face, size)
        while size > 12 and font.getlength(text) > 800 - 2*x:
            size -= 1
            font = ImageFont.truetype(face, size)
        pen.text((x, y), text, font=font, fill=ink)

    pen.rectangle((0, 0, 799, 71), fill=0)
    label(32, 16, "E-PAPER   /   SAFE MODE", 31, bold=True, ink=255)
    label(32, 98, "Display app stopped", 47, bold=True)
    label(32, 165, "3 failures in 5 minutes. Automatic starts paused.", 25)
    for n, line in enumerate(textwrap.wrap(reason, width=39)[:3]):
        label(32, 222 + n*34, line, 25, bold=True)
    pen.line((32, 352, 768, 352), fill=0, width=2)
    label(32, 371, "Check the service logs over SSH", 24)
    label(32, 412, "journalctl -u epaper-display -n 80", 29, bold=True)
    return page


def show_error(reason):
    # Run after the app has exited. The lockout remains if the driver fails.
    from config import SAFETY_MINIMUM
    time.sleep(max(5, SAFETY_MINIMUM))
    if any(p.exists() for p in BOOT_FLAGS):
        return
    page = error_page(reason)
    from waveshare_epd import epd7in5_V2
    epd = epd7in5_V2.EPD()
    try:
        if epd.init() != 0:
            raise OSError("Display initialization failed")
        epd.display(epd.getbuffer(page))
    finally:
        epd.sleep()


def report():
    result = os.environ.get("SERVICE_RESULT", "success")
    if result in ("success", "exec-condition") or disabled():
        return
    now = time.monotonic()
    try:
        history = json.loads(HISTORY.read_text())
        history = [t for t in history if 0 <= now - t < 300]
    except (OSError, ValueError, TypeError):
        history = []
    history.append(now)
    HISTORY.write_text(json.dumps(history))
    reason = f"{result} / {os.environ.get('EXIT_STATUS', 'unknown exit')}"
    if ERROR.exists():
        reason = ERROR.read_text(encoding="utf-8")[:105]
    print(f"E-paper failure {len(history)}/3: {reason}", flush=True)
    if len(history) < 3:
        return
    SAFE.parent.mkdir(parents=True, exist_ok=True)
    SAFE.write_text(f"{time.ctime()}\n{reason}\nCheck journalctl -u epaper-display\n")
    print(f"Automatic starts disabled by {SAFE}", flush=True)
    try:
        show_error(reason)
    except Exception:
        traceback.print_exc()


if __name__ == "__main__":
    if sys.argv[1:] == ["report"]:
        report()
    elif sys.argv[1:] == ["start"]:
        from updater.launcher import supervise
        raise SystemExit(supervise())
    elif sys.argv[1:] == ["child"]:
        run()
    else:
        raise SystemExit("Expected start or report")
