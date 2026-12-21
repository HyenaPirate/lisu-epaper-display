from .block import Block


class TextBlock(Block):
    """Static text from config, optionally overridden by live data."""

    def render(self, width: int, height: int):
        image, draw, box = self.create_image(width, height)
        title = self.config.get("title", "")
        text = self.data.get("text", self.config.get("text", ""))
        if text is None:
            text = "Unavailable"
        if title:
            title_box, box = self.split_vertical(box, 0.25)
            self.draw_text(draw, title, title_box, bold=True, max_size=28)
        self.draw_text(draw, text, box, wrap=True, max_size=64)
        return image
