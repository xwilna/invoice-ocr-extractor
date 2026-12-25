from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from invoice_ocr.preprocess import (
    ImageLoadError,
    PreprocessConfig,
    deskew_image,
    estimate_skew_angle,
    load_image,
    otsu_threshold,
    preprocess_image,
)


def _line_image(angle: float = 0.0) -> Image.Image:
    image = Image.new("L", (640, 320), 255)
    draw = ImageDraw.Draw(image)
    for y in range(60, 280, 40):
        draw.line((40, y, 600, y), fill=0, width=5)
    if angle:
        image = image.rotate(angle, resample=Image.Resampling.BILINEAR, expand=False, fillcolor=255)
    return image


class TestLoadImage:
    def test_load_from_path(self, repo_fixtures_dir: Path) -> None:
        image = load_image(repo_fixtures_dir / "inv_us_001.png")
        assert image.mode == "RGB"
        assert image.size[0] > 0

    def test_load_from_bytes(self, repo_fixtures_dir: Path) -> None:
        raw = (repo_fixtures_dir / "inv_us_001.png").read_bytes()
        image = load_image(raw)
        assert image.mode == "RGB"

    def test_load_from_pil_image_returns_copy(self) -> None:
        source = Image.new("RGB", (20, 20), "white")
        loaded = load_image(source)
        assert loaded is not source
        assert loaded.size == (20, 20)

    def test_rgba_is_flattened_on_white(self) -> None:
        source = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
        loaded = load_image(source)
        assert loaded.mode == "RGB"
        assert loaded.getpixel((0, 0)) == (255, 255, 255)

    def test_empty_bytes_rejected(self) -> None:
        with pytest.raises(ImageLoadError):
            load_image(b"")

    def test_invalid_bytes_rejected(self) -> None:
        with pytest.raises(ImageLoadError):
            load_image(b"definitely not an image")

    def test_missing_path_rejected(self, tmp_path: Path) -> None:
        with pytest.raises(ImageLoadError):
            load_image(tmp_path / "missing.png")


class TestPreprocess:
    def test_default_config_grayscale_and_resize(self, repo_fixtures_dir: Path) -> None:
        source = load_image(repo_fixtures_dir / "inv_us_001.png")
        processed = preprocess_image(source)
        assert processed.mode == "L"
        assert processed.width == 1600
        assert processed.height > 0

    def test_target_width_none_keeps_dimensions(self) -> None:
        source = Image.new("RGB", (300, 120), "white")
        processed = preprocess_image(
            source,
            PreprocessConfig(target_width=None, grayscale=False, autocontrast=False),
        )
        assert processed.mode == "RGB"
        assert processed.size == (300, 120)

    def test_otsu_threshold_binary_output(self, repo_fixtures_dir: Path) -> None:
        source = load_image(repo_fixtures_dir / "inv_us_001.png")
        processed = preprocess_image(
            source,
            PreprocessConfig(target_width=None, threshold="otsu"),
        )
        values = set(int(value) for value in np.unique(np.asarray(processed)))
        assert values <= {0, 255}
        assert values == {0, 255}

    def test_fixed_threshold(self) -> None:
        source = Image.new("RGB", (40, 40), "white")
        draw = ImageDraw.Draw(source)
        draw.rectangle((10, 10, 30, 30), fill=(40, 40, 40))
        processed = preprocess_image(
            source,
            PreprocessConfig(target_width=None, threshold=128),
        )
        assert processed.getpixel((0, 0)) == 255
        assert processed.getpixel((20, 20)) == 0

    def test_denoise_and_deskew_run(self) -> None:
        processed = preprocess_image(
            _line_image().convert("RGB"),
            PreprocessConfig(target_width=None, threshold="otsu", denoise=True, deskew=True),
        )
        assert processed.mode == "L"

    def test_otsu_threshold_value(self) -> None:
        image = Image.new("L", (20, 20), 200)
        for x in range(10):
            image.putpixel((x, 0), 10)
        threshold = otsu_threshold(image)
        assert 0 <= threshold <= 255


class TestDeskew:
    def test_straight_lines_angle_near_zero(self) -> None:
        assert abs(estimate_skew_angle(_line_image())) < 0.5

    def test_skewed_lines_recovered(self) -> None:
        skewed = _line_image(angle=4.0)
        estimated = estimate_skew_angle(skewed)
        # Rotating the +4 deg skewed image back needs about -4 deg.
        assert abs(estimated - (-4.0)) <= 1.5

        fixed = deskew_image(skewed)
        assert fixed.size[0] >= skewed.size[0]
        assert abs(estimate_skew_angle(fixed.convert("L"))) < 1.0
