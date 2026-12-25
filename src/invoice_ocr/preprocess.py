"""Image loading and preprocessing for invoice / receipt OCR.

Pure Pillow + NumPy implementation (no OpenCV required). Steps:

1. Optional deskew (projection-profile variance search over small angles)
2. Optional resize to a target width (LANCZOS) — small receipt crops benefit
   from upscaling before OCR
3. Grayscale conversion
4. Autocontrast (with cutoff) or Otsu / fixed thresholding
5. Optional median denoise
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Union

import numpy as np
from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError

ImageSource = Union[bytes, str, Path, Image.Image]
ThresholdMode = Union[int, Literal["otsu"], None]


class ImageLoadError(ValueError):
    """Raised when the input cannot be decoded as an image."""


@dataclass(frozen=True)
class PreprocessConfig:
    """Configuration for :func:`preprocess_image`."""

    target_width: int | None = 1600
    grayscale: bool = True
    autocontrast: bool = True
    threshold: ThresholdMode = None
    denoise: bool = False
    deskew: bool = False
    max_skew_deg: float = 7.0


def _flatten_to_rgb(image: Image.Image) -> Image.Image:
    """Convert any PIL image (including RGBA / palette) to an RGB image."""
    if image.mode == "RGB":
        return image.copy()
    if image.mode in ("RGBA", "LA") or (
        image.mode == "P" and "transparency" in image.info
    ):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, "white")
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


def load_image(source: ImageSource) -> Image.Image:
    """Load an image from bytes, a file path, or an existing PIL image.

    Raises :class:`ImageLoadError` for undecodable or empty inputs.
    """
    if isinstance(source, Image.Image):
        source.load()
        return _flatten_to_rgb(source)
    if isinstance(source, (bytes, bytearray)):
        if not source:
            raise ImageLoadError("Image data is empty")
        try:
            with Image.open(io.BytesIO(bytes(source))) as img:
                img.load()
                return _flatten_to_rgb(img)
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise ImageLoadError(f"Could not decode image bytes: {exc}") from exc
    path = Path(source)
    if not path.exists():
        raise ImageLoadError(f"Image file does not exist: {path}")
    if path.stat().st_size == 0:
        raise ImageLoadError(f"Image file is empty: {path}")
    try:
        with Image.open(path) as img:
            img.load()
            return _flatten_to_rgb(img)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ImageLoadError(f"Could not decode image file '{path}': {exc}") from exc


def otsu_threshold(image: Image.Image) -> int:
    """Compute an Otsu threshold (0-255) for a grayscale image."""
    gray = image.convert("L")
    array = np.asarray(gray, dtype=np.uint8)
    histogram = np.bincount(array.ravel(), minlength=256).astype(np.float64)
    total = histogram.sum()
    if total == 0:
        return 127
    bins = np.arange(256, dtype=np.float64)
    weight_bg = np.cumsum(histogram)
    weight_fg = total - weight_bg
    sum_total = (histogram * bins).sum()
    sum_bg = np.cumsum(histogram * bins)
    variance = np.zeros(256, dtype=np.float64)
    valid = (weight_bg > 0) & (weight_fg > 0)
    mean_bg = np.zeros(256, dtype=np.float64)
    mean_fg = np.zeros(256, dtype=np.float64)
    mean_bg[valid] = sum_bg[valid] / weight_bg[valid]
    mean_fg[valid] = (sum_total - sum_bg[valid]) / weight_fg[valid]
    variance[valid] = weight_bg[valid] * weight_fg[valid] * (mean_bg[valid] - mean_fg[valid]) ** 2
    return int(np.argmax(variance))


def estimate_skew_angle(image: Image.Image, max_skew_deg: float = 7.0, step: float = 0.5) -> float:
    """Estimate document skew angle in degrees via projection-profile variance.

    The returned angle is the rotation to apply (PIL convention, counter-
    clockwise positive) that maximizes horizontal ink-projection variance.
    """
    gray = image.convert("L")
    # Downscale for speed; skew estimation does not need full resolution.
    target_width = 600
    if gray.width > target_width:
        ratio = target_width / gray.width
        gray = gray.resize((target_width, max(1, int(round(gray.height * ratio)))), Image.Resampling.BILINEAR)

    array = np.asarray(gray, dtype=np.uint8)
    ink = (array < 160).astype(np.float32)
    if ink.sum() < 50:
        return 0.0

    angles = np.arange(-max_skew_deg, max_skew_deg + step / 2, step)
    best_angle = 0.0
    best_score = -1.0
    for angle in angles:
        rotated = gray.rotate(float(angle), resample=Image.Resampling.BILINEAR, expand=False, fillcolor=255)
        rot_ink = (np.asarray(rotated, dtype=np.uint8) < 160).astype(np.float32)
        profile = rot_ink.sum(axis=1)
        score = float(profile.var())
        if score > best_score + 1e-9:
            best_score = score
            best_angle = float(angle)
    return round(best_angle, 2)


def deskew_image(image: Image.Image, max_skew_deg: float = 7.0, min_angle: float = 0.25) -> Image.Image:
    """Rotate an image to correct small skew; no-op for near-zero angles."""
    angle = estimate_skew_angle(image, max_skew_deg=max_skew_deg)
    if abs(angle) < min_angle:
        return image
    background = 255 if image.mode == "L" else (255, 255, 255)
    return image.rotate(
        angle,
        resample=Image.Resampling.BICUBIC,
        expand=True,
        fillcolor=background,
    )


def preprocess_image(image: Image.Image, config: PreprocessConfig | None = None) -> Image.Image:
    """Run the configured preprocessing pipeline and return a new image."""
    config = config or PreprocessConfig()
    working = _flatten_to_rgb(image)

    if config.deskew:
        working = deskew_image(working, max_skew_deg=config.max_skew_deg)

    if config.target_width and working.width != config.target_width:
        ratio = config.target_width / working.width
        new_height = max(1, int(round(working.height * ratio)))
        working = working.resize((config.target_width, new_height), Image.Resampling.LANCZOS)

    if config.grayscale:
        working = working.convert("L")

    if config.autocontrast:
        working = ImageOps.autocontrast(working, cutoff=1)

    if config.threshold is not None:
        gray = working.convert("L")
        threshold_value = otsu_threshold(gray) if config.threshold == "otsu" else int(config.threshold)
        array = np.asarray(gray, dtype=np.uint8)
        binary = np.where(array >= threshold_value, 255, 0).astype(np.uint8)
        working = Image.fromarray(binary, mode="L")

    if config.denoise:
        working = working.filter(ImageFilter.MedianFilter(size=3))

    return working
