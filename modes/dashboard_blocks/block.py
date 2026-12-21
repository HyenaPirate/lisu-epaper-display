from abc import ABC, abstractmethod
from copy import deepcopy
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont


@lru_cache(maxsize=128)
def _font(path: str, size: int):
    return ImageFont.truetype(path, size)


class Block(ABC):
    """Render a self-contained monochrome image; no I/O or hardware access.

    DashboardMode owns synchronization between update_data() and render().
    Boxes passed to drawing helpers are (left, top, right, bottom), with
    right and bottom exclusive.
    """

    FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    BOLD_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

    def __init__(self, config: dict):
        if not isinstance(config, dict):
            raise TypeError("Block config must be a dictionary")
        self.config = deepcopy(config)
        self.data = {}
        if type(self.config.get("border", True)) is not bool:
            raise ValueError("border must be a boolean")

    def update_data(self, data: dict):
        """Merge a partial update into the block's temporary data."""
        if not isinstance(data, dict):
            raise TypeError("Block data must be a dictionary")
        self.data.update(deepcopy(data))

    def clear_data(self):
        """Discard remote values when they are no longer available."""
        self.data.clear()

    def create_image(self, width: int, height: int):
        if type(width) is not int or type(height) is not int or min(width, height) < 1:
            raise ValueError("Block dimensions must be positive integers")
        image = Image.new("1", (width, height), 1)
        draw = ImageDraw.Draw(image)
        border = self.config.get("border", True)
        if border:
            draw.rectangle((0, 0, width - 1, height - 1), outline=0)
        padding = min(12, max(2, min(width, height) // 14))
        if not border:
            padding = max(1, padding - 1)
        padding = min(padding, (min(width, height) - 1) // 2)
        return image, draw, (padding, padding, width - padding, height - padding)

    @classmethod
    def get_font(cls, size: int, bold: bool = False):
        return _font(cls.BOLD_FONT if bold else cls.FONT, size)

    @staticmethod
    def split_vertical(box, ratio):
        left, top, right, bottom = box
        middle = top + int((bottom - top) * ratio)
        return (left, top, right, middle), (left, middle, right, bottom)

    @staticmethod
    def _wrap(draw, text, font, width):
        """Wrap words, breaking long tokens when necessary."""
        lines = []
        for paragraph in text.split("\n"):
            line = ""
            for word in paragraph.split():
                candidate = f"{line} {word}" if line else word
                if draw.textlength(candidate, font=font) <= width:
                    line = candidate
                    continue
                if line:
                    lines.append(line)
                    line = ""
                # Break an unspaced token (e.g. a long entity name).
                for char in word:
                    if line and draw.textlength(line + char, font=font) > width:
                        lines.append(line)
                        line = char
                    else:
                        line += char
            lines.append(line)
        return "\n".join(lines)

    def draw_text(self, draw, text, box, *, bold=False, wrap=False, max_size=160):
        """Fit and center text inside its region using actual glyph bounds."""
        left, top, right, bottom = box
        width, height = right - left, bottom - top
        text = str(text)
        if not text or width <= 0 or height <= 0:
            return
        if not wrap:
            text = " ".join(text.splitlines())
        # Bounded search for a suitable font size; a tiny box can stay blank.
        low, high = 1, max(1, min(max_size, height * 2))
        best = None
        while low <= high:
            size = (low + high) // 2
            font = self.get_font(size, bold)
            content = self._wrap(draw, text, font, width) if wrap else text
            spacing = max(1, size // 5)
            bounds = draw.multiline_textbbox((0, 0), content, font=font,
                                             spacing=spacing, align="center")
            text_width = bounds[2] - bounds[0]
            text_height = bounds[3] - bounds[1]
            if text_width <= width and text_height <= height:
                best = (font, content, spacing, bounds)
                low = size + 1
            else:
                high = size - 1
        if best is None:
            return
        font, content, spacing, bounds = best
        x = left + (width - (bounds[2] - bounds[0])) // 2 - bounds[0]
        y = top + (height - (bounds[3] - bounds[1])) // 2 - bounds[1]
        draw.multiline_text((x, y), content, font=font, fill=0,
                            spacing=spacing, align="center")

    @abstractmethod
    def render(self, width: int, height: int) -> Image.Image:
        pass
