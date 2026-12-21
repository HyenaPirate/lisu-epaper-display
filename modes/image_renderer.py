"""Render one file at any dashboard block or panel size."""
from PIL import Image, ImageOps

SIZING = ("fit", "fill", "stretch")


def render_image(path, size, *, sizing="fit", dither=True):
    if sizing not in SIZING or type(dither) is not bool:
        raise ValueError("Expected fit, fill or stretch and a boolean dither")
    with Image.open(path) as source:
        source.draft("RGB", size)
        image = ImageOps.exif_transpose(source)
        if "A" in image.getbands() or "transparency" in image.info:
            rgba = image.convert("RGBA")
            page = Image.new("L", image.size, 255)
            page.paste(rgba.convert("L"), mask=rgba.getchannel("A"))
        else:
            page = image.convert("L")
        method = Image.Resampling.LANCZOS
        if sizing == "fit":
            page = ImageOps.pad(page, size, method=method, color=255)
        elif sizing == "fill":
            page = ImageOps.fit(page, size, method=method)
        else:
            page = page.resize(size, method)
        return page.convert("1", dither=Image.Dither.FLOYDSTEINBERG
                            if dither else Image.Dither.NONE)
