"""Static images from the Pi's local collection. No network or GPIO access."""
import logging
from pathlib import Path
from threading import Lock

from PIL import Image

from config import PROJECT_ROOT
from ..image_renderer import render_image, SIZING
from .block import Block

log = logging.getLogger(__name__)
ROOT = PROJECT_ROOT / "storage" / "assets" / "images"
EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
_decode = Lock()


def valid_filename(name):
    return (isinstance(name, str) and 1 <= len(name) <= 255
            and not name.startswith("/") and "\\" not in name
            and all(part and not part.startswith(".") for part in name.split("/"))
            and name.isprintable() and Path(name).suffix.lower() in EXTENSIONS)


def local_path(name):
    if not valid_filename(name):
        raise ValueError("Choose a relative image filename")
    base = ROOT.resolve()
    path = (base / name).resolve(strict=True)
    if not path.is_relative_to(base) or not path.is_file():
        raise ValueError("Image outside the local collection")
    return path


def list_images():
    """Bound the list reply. A relative name can always be entered by hand."""
    files = []
    for path in ROOT.rglob("*"):
        name = path.relative_to(ROOT).as_posix()
        if not valid_filename(name):
            continue
        try:
            local_path(name)
            name.encode("utf-8")
        except (OSError, RuntimeError, ValueError):
            continue
        if len(files) == 128:
            return {"files": sorted(files, key=str.casefold), "truncated": True}
        files.append(name)
    return {"files": sorted(files, key=str.casefold), "truncated": False}


class ImageBlock(Block):
    def __init__(self, config):
        super().__init__(config)
        self.filename = config.get("filename")
        self.sizing = config.get("sizing", "fit")
        self.dither = config.get("dither", True)
        if not valid_filename(self.filename):
            raise ValueError("Expected a relative image filename under storage/assets/images")
        if self.sizing not in SIZING or type(self.dither) is not bool:
            raise ValueError("Invalid image sizing or dithering setting")
        self._key = self._frame = self._error = None

    def prepare(self, width, height):
        """Called from DashboardMode before drawing, including for Pi previews."""
        try:
            path = local_path(self.filename)
            info = path.stat()
            key = (path, info.st_ino, info.st_mtime_ns, info.st_size, width, height)
            if self._key == key:
                return
            # Keep full-resolution decoding serial even if HA requests a preview.
            with _decode:
                with Image.open(path) as src:
                    if src.width * src.height > 20000000:
                        raise ValueError("Image exceeds 20 megapixels")
                self._frame = render_image(path, (width, height),
                                           sizing=self.sizing, dither=self.dither)
            self._key, self._error = key, None
        except Exception as exc:
            # One bad or partially copied asset must not bring down the dashboard.
            self._frame = self._key = None
            reason = "Image missing" if isinstance(exc, FileNotFoundError) else "Image unavailable"
            if self._error != reason:
                log.warning("Dashboard image %r: %s", self.filename, exc)
            self._error = reason

    def render(self, width, height):
        if self._frame is None or self._frame.size != (width, height):
            page, draw, box = self.create_image(width, height)
            title, detail = self.split_vertical(box, .53)
            self.draw_text(draw, self._error or "Image unavailable", title, bold=True, max_size=24)
            self.draw_text(draw, self.filename, detail, max_size=16)
            return page
        page = self._frame.copy()
        if self.config.get("border", True):
            from PIL import ImageDraw
            ImageDraw.Draw(page).rectangle((0, 0, width-1, height-1), outline=0)
        return page
