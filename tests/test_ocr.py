from __future__ import annotations

import shutil

import pytest
from PIL import Image

from invoice_ocr.ocr import (
    FixtureTextBackend,
    OCRBackend,
    OCRUnavailableError,
    TesseractOCRBackend,
    TextLineFixtureBackend,
    default_backend,
)


class TestFixtureBackend:
    def test_returns_configured_text(self) -> None:
        backend = FixtureTextBackend("Vendor: Acme")
        assert backend.name == "fixture_text"
        assert backend.is_available() is True
        assert backend.extract_text(Image.new("RGB", (5, 5), "white")) == "Vendor: Acme"

    def test_alias(self) -> None:
        assert TextLineFixtureBackend is FixtureTextBackend

    def test_satisfies_protocol(self) -> None:
        assert isinstance(FixtureTextBackend("x"), OCRBackend)


class TestTesseractBackend:
    def test_availability_matches_binary_presence(self) -> None:
        backend = TesseractOCRBackend(lang="eng")
        has_binary = shutil.which("tesseract") is not None
        assert backend.is_available() == has_binary
        assert default_backend().name == "tesseract"

    def test_lang_and_command_configuration(self) -> None:
        backend = TesseractOCRBackend(lang="eng", tesseract_cmd="/opt/custom/tesseract", psm=4)
        assert backend.lang == "eng"
        assert backend.tesseract_cmd == "/opt/custom/tesseract"
        assert backend.psm == 4

    def test_missing_binary_raises_clear_error(self) -> None:
        if shutil.which("tesseract") is not None:
            pytest.skip("tesseract binary is installed in this environment")
        backend = TesseractOCRBackend(lang="eng")
        assert backend.is_available() is False
        assert "tesseract" in (backend.availability_error() or "").lower()
        with pytest.raises(OCRUnavailableError, match="Tesseract binary not found"):
            backend.extract_text(Image.new("RGB", (20, 20), "white"))

    def test_available_backend_extracts_text(self) -> None:
        if shutil.which("tesseract") is None:
            pytest.skip("tesseract binary not installed in this environment")
        backend = TesseractOCRBackend(lang="eng")
        text = backend.extract_text(Image.new("RGB", (80, 40), "white"))
        assert isinstance(text, str)
