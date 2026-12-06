"""Give Tesseract a larger, higher-contrast page. Phone photos are often small and grey."""

from PIL import Image, ImageFilter, ImageOps

_TARGET_LONG_EDGE = 1800


def preprocess(image: Image.Image) -> Image.Image:
    """Grayscale, upscale, stretch contrast, and sharpen. Safe on a clean scan too."""
    grey = image.convert("L")
    long_edge = max(grey.size)
    if long_edge < _TARGET_LONG_EDGE and long_edge > 0:
        scale = _TARGET_LONG_EDGE / long_edge
        grey = grey.resize(
            (max(1, int(grey.width * scale)), max(1, int(grey.height * scale))),
            Image.Resampling.LANCZOS,
        )
    grey = ImageOps.autocontrast(grey, cutoff=1)
    return grey.filter(ImageFilter.UnsharpMask(radius=1.4, percent=140, threshold=3))
