"""Invoice OCR Extractor.

End-to-end invoice & receipt OCR + structured JSON extraction pipeline with
Persian/Arabic digit normalization, a FastAPI service, fixture evaluation, and
a pluggable OCR backend (Tesseract production backend + fixture backend for
deterministic tests).
"""

__version__ = "0.1.0"

__all__ = ["__version__"]
