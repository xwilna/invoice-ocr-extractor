"""FastAPI service for the invoice OCR + structured extraction pipeline.

Endpoints:
- ``GET  /``              minimal HTML demo page (image upload + text paste)
- ``GET  /health``        service and OCR backend availability
- ``POST /extract-text``  normalize + parse raw invoice text (JSON body)
- ``POST /extract-image`` preprocess + OCR an uploaded image, then parse fields
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from . import __version__
from .demo_page import DEMO_PAGE_HTML
from .normalize import normalize_text
from .ocr import OCRBackend, OCRUnavailableError, TesseractOCRBackend, default_backend
from .parser import InvoiceData, parse_invoice
from .preprocess import ImageLoadError, load_image, preprocess_image

MAX_UPLOAD_BYTES_DEFAULT = 10 * 1024 * 1024  # 10 MB
_ALLOWED_CONTENT_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
    "image/bmp",
    "image/tiff",
    "application/octet-stream",
    None,
    "",
}


class HealthResponse(BaseModel):
    status: str
    service: str = "invoice-ocr-extractor"
    version: str
    ocr_backend: str
    backend_available: bool
    tesseract_available: bool
    detail: str | None = None


class ExtractTextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=50_000)

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "text": (
                        "Vendor: Acme Office Supply LLC\n"
                        "Invoice No: INV-2026-0042\n"
                        "Date: 2026-03-14\n"
                        "Subtotal $240.00\n"
                        "Tax $19.20\n"
                        "Total $259.20"
                    )
                }
            ]
        }
    }


class ExtractTextResponse(BaseModel):
    normalized_text: str
    invoice: InvoiceData


class ExtractImageResponse(BaseModel):
    backend: str
    filename: str
    invoice: InvoiceData


def _backend_availability_detail(backend: OCRBackend) -> str | None:
    reason = getattr(backend, "availability_error", None)
    if callable(reason):
        return reason()
    return None if backend.is_available() else f"OCR backend '{backend.name}' is not available"


def create_app(
    ocr_backend: OCRBackend | None = None,
    *,
    max_upload_bytes: int = MAX_UPLOAD_BYTES_DEFAULT,
) -> FastAPI:
    """Build the FastAPI application with an injectable OCR backend."""
    backend: OCRBackend = ocr_backend or default_backend()

    app = FastAPI(
        title="Invoice OCR Extractor",
        description=(
            "End-to-end invoice & receipt OCR + structured JSON extraction "
            "(English and Persian/Arabic digits)."
        ),
        version=__version__,
    )
    app.state.ocr_backend = backend
    app.state.max_upload_bytes = max_upload_bytes

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def demo_page() -> HTMLResponse:
        return HTMLResponse(DEMO_PAGE_HTML)

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        available = bool(backend.is_available())
        return HealthResponse(
            status="ok",
            version=__version__,
            ocr_backend=backend.name,
            backend_available=available,
            tesseract_available=TesseractOCRBackend().is_available(),
            detail=_backend_availability_detail(backend),
        )

    @app.post("/extract-text", response_model=ExtractTextResponse)
    def extract_text(payload: ExtractTextRequest) -> ExtractTextResponse:
        normalized = normalize_text(payload.text)
        if not normalized:
            raise HTTPException(status_code=422, detail="Text is empty after normalization.")
        invoice = parse_invoice(normalized)
        return ExtractTextResponse(normalized_text=normalized, invoice=invoice)

    @app.post("/extract-image", response_model=ExtractImageResponse)
    async def extract_image(file: UploadFile = File(...)) -> ExtractImageResponse:
        filename = Path(file.filename or "upload").name
        if file.content_type not in _ALLOWED_CONTENT_TYPES:
            raise HTTPException(
                status_code=415,
                detail=(
                    f"Unsupported content type '{file.content_type}'. "
                    "Upload a PNG, JPEG, WebP, BMP or TIFF image."
                ),
            )

        raw = await file.read(max_upload_bytes + 1)
        if len(raw) > max_upload_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File is too large. Maximum upload size is {max_upload_bytes} bytes.",
            )
        if not raw:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")

        try:
            image = load_image(raw)
        except ImageLoadError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if not backend.is_available():
            reason = _backend_availability_detail(backend) or "unavailable"
            raise HTTPException(
                status_code=503,
                detail=(
                    f"OCR backend '{backend.name}' is not available: {reason}. "
                    "Install Tesseract (`tesseract-ocr` + `tesseract-ocr-fas`) or run "
                    "the Docker image; `/extract-text` works without it."
                ),
            )

        processed = preprocess_image(image)
        try:
            text = backend.extract_text(processed)
        except OCRUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        invoice = parse_invoice(text)
        return ExtractImageResponse(backend=backend.name, filename=filename, invoice=invoice)

    return app


app = create_app()


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run("invoice_ocr.api:app", host="0.0.0.0", port=8000)
