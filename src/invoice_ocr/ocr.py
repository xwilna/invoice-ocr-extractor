"""Pluggable OCR backends.

- :class:`TesseractOCRBackend` shells out to the ``tesseract`` binary through
  ``pytesseract``. Availability is checked explicitly and a clear
  :class:`OCRUnavailableError` is raised when the binary is missing.
- :class:`FixtureTextBackend` replays a known text for tests and demos. It does
  **not** perform OCR and is never used as a silent fallback for Tesseract.
"""

from __future__ import annotations

import os
import shutil
from typing import Protocol, runtime_checkable

from PIL import Image

OCR_ENV_LANG = "INVOICE_OCR_LANG"


class OCRUnavailableError(RuntimeError):
    """Raised when an OCR backend cannot run in the current environment."""


@runtime_checkable
class OCRBackend(Protocol):
    """Minimal interface implemented by every OCR backend."""

    name: str

    def is_available(self) -> bool:
        """Return True when the backend can process images right now."""

    def extract_text(self, image: Image.Image) -> str:
        """Extract plain text from an image (one line per detected text line)."""


class TesseractOCRBackend:
    """OCR through the ``tesseract`` executable (via ``pytesseract``)."""

    name = "tesseract"

    def __init__(
        self,
        lang: str | None = None,
        *,
        tesseract_cmd: str | None = None,
        psm: int = 6,
        timeout: int = 30,
    ) -> None:
        self.lang = lang or os.environ.get(OCR_ENV_LANG, "eng+fas")
        self.tesseract_cmd = tesseract_cmd
        self.psm = psm
        self.timeout = timeout

    def _binary_path(self) -> str | None:
        return shutil.which(self.tesseract_cmd or "tesseract")

    @staticmethod
    def _pytesseract_installed() -> bool:
        try:
            import pytesseract  # noqa: F401
        except ImportError:
            return False
        return True

    def is_available(self) -> bool:
        return self._binary_path() is not None and self._pytesseract_installed()

    def _require_available(self) -> None:
        if self._binary_path() is None:
            raise OCRUnavailableError(
                "Tesseract binary not found on PATH. Install the system package "
                "`tesseract-ocr` (plus `tesseract-ocr-fas` for Persian text), or run "
                "the provided Docker image which bundles it. The `/extract-text` "
                "endpoint and the parser tests work without Tesseract."
            )
        if not self._pytesseract_installed():
            raise OCRUnavailableError(
                "Python package `pytesseract` is not installed. Run "
                "`pip install -r requirements.txt` (or `pip install pytesseract`)."
            )

    def availability_error(self) -> str | None:
        """Return a human-readable reason when unavailable, else ``None``."""
        if self._binary_path() is None:
            return "tesseract binary not found on PATH"
        if not self._pytesseract_installed():
            return "pytesseract Python package not installed"
        return None

    def extract_text(self, image: Image.Image) -> str:
        self._require_available()
        import pytesseract

        if self.tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = self.tesseract_cmd
        config = f"--oem 3 --psm {self.psm}"
        try:
            text = pytesseract.image_to_string(
                image,
                lang=self.lang,
                config=config,
                timeout=self.timeout,
            )
        except pytesseract.TesseractNotFoundError as exc:  # pragma: no cover - defensive
            raise OCRUnavailableError(f"Tesseract binary not found: {exc}") from exc
        except RuntimeError as exc:  # e.g. missing traineddata for a language
            raise OCRUnavailableError(f"Tesseract failed to process the image: {exc}") from exc
        return text.strip()


class FixtureTextBackend:
    """Replay a fixed text string — for unit tests, API tests and demos only.

    This backend deliberately performs no image recognition. It exists so the
    preprocessing, normalization, parsing, API and evaluation plumbing can be
    exercised deterministically in environments without Tesseract.
    """

    name = "fixture_text"

    def __init__(self, text: str) -> None:
        self._text = text

    def is_available(self) -> bool:
        return True

    def extract_text(self, image: Image.Image) -> str:  # noqa: ARG002 - protocol signature
        return self._text


# Convenience alias matching the "TextLineFixtureBackend" name in the brief.
TextLineFixtureBackend = FixtureTextBackend
MockOCRBackend = FixtureTextBackend


def default_backend(lang: str | None = None) -> TesseractOCRBackend:
    """Return the production OCR backend (Tesseract)."""
    return TesseractOCRBackend(lang=lang)


__all__ = [
    "OCRBackend",
    "OCRUnavailableError",
    "TesseractOCRBackend",
    "FixtureTextBackend",
    "TextLineFixtureBackend",
    "MockOCRBackend",
    "default_backend",
]
