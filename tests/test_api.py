from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from invoice_ocr.api import create_app
from invoice_ocr.fixtures import FIXTURES, render_invoice_image
from invoice_ocr.ocr import FixtureTextBackend, OCRUnavailableError, TesseractOCRBackend
from invoice_ocr.preprocess import ImageLoadError  # noqa: F401 - ensures import path works


def _png_bytes(text: str) -> bytes:
    import io

    image = render_invoice_image(text)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture()
def en_fixture_text() -> str:
    return next(spec.text for spec in FIXTURES if spec.fixture_id == "inv_us_001")


@pytest.fixture()
def client(en_fixture_text: str) -> TestClient:
    return TestClient(create_app(FixtureTextBackend(en_fixture_text)))


class UnavailableBackend:
    name = "unavailable_test"

    def is_available(self) -> bool:
        return False

    def extract_text(self, image: Image.Image) -> str:  # pragma: no cover - must not run
        raise AssertionError("extract_text must not be called when unavailable")


class FailingBackend:
    name = "failing_test"

    def is_available(self) -> bool:
        return True

    def extract_text(self, image: Image.Image) -> str:
        raise OCRUnavailableError("tesseract crashed spectacularly")


class TestHealthAndDemo:
    def test_health(self, client: TestClient) -> None:
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["service"] == "invoice-ocr-extractor"
        assert data["ocr_backend"] == "fixture_text"
        assert data["backend_available"] is True
        assert data["tesseract_available"] == TesseractOCRBackend().is_available()
        assert data["version"] == "0.1.0"

    def test_health_unavailable_backend(self) -> None:
        client = TestClient(create_app(UnavailableBackend()))
        data = client.get("/health").json()
        assert data["backend_available"] is False
        assert data["ocr_backend"] == "unavailable_test"
        assert data["detail"] == "OCR backend 'unavailable_test' is not available"

    def test_demo_page(self, client: TestClient) -> None:
        response = client.get("/")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        body = response.text
        assert "Invoice OCR Extractor" in body
        assert 'id="file"' in body
        assert "/extract-image" in body
        assert "/extract-text" in body

    def test_openapi_lists_endpoints(self, client: TestClient) -> None:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = response.json()["paths"]
        for path in ("/health", "/extract-text", "/extract-image"):
            assert path in paths


class TestExtractText:
    def test_english_invoice(self, client: TestClient, en_fixture_text: str) -> None:
        response = client.post("/extract-text", json={"text": en_fixture_text})
        assert response.status_code == 200
        data = response.json()
        invoice = data["invoice"]
        assert invoice["vendor"] == "Acme Office Supply LLC"
        assert invoice["invoice_number"] == "INV-2026-0042"
        assert invoice["date"] == "2026-03-14"
        assert invoice["currency"] == "USD"
        assert invoice["subtotal"] == 240.0
        assert isinstance(invoice["total"], float)
        assert invoice["total"] == 259.2
        assert invoice["warnings"] == []
        assert invoice["confidence"] == 1.0
        assert "Acme Office Supply LLC" in data["normalized_text"]

    def test_persian_invoice(self, client: TestClient) -> None:
        text = (
            "فروشنده: دفتر خدمات فنی آریا\n"
            "شماره فاکتور: ۰۰۴۲\n"
            "تاریخ: ۲۰۲۶/۰۱/۰۲\n"
            "جمع جزء ۴۵۰٬۰۰۰ تومان\n"
            "مالیات ۴۵٬۰۰۰ تومان\n"
            "قابل پرداخت ۴۹۵٬۰۰۰ تومان\n"
        )
        response = client.post("/extract-text", json={"text": text})
        assert response.status_code == 200
        invoice = response.json()["invoice"]
        assert invoice["vendor"] == "دفتر خدمات فنی آریا"
        assert invoice["invoice_number"] == "0042"
        assert invoice["date"] == "2026-01-02"
        assert invoice["currency"] == "TOMAN"
        assert invoice["total"] == 495000.0
        assert invoice["warnings"] == []

    def test_whitespace_only_text_returns_422(self, client: TestClient) -> None:
        response = client.post("/extract-text", json={"text": "   \n\t  "})
        assert response.status_code == 422
        assert "empty after normalization" in response.json()["detail"]

    def test_missing_text_field_returns_422(self, client: TestClient) -> None:
        response = client.post("/extract-text", json={})
        assert response.status_code == 422


class TestExtractImage:
    def test_success(self, client: TestClient, en_fixture_text: str) -> None:
        png = _png_bytes(en_fixture_text)
        response = client.post(
            "/extract-image",
            files={"file": ("receipt.png", png, "image/png")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["backend"] == "fixture_text"
        assert data["filename"] == "receipt.png"
        invoice = data["invoice"]
        assert invoice["vendor"] == "Acme Office Supply LLC"
        assert invoice["total"] == 259.2
        assert invoice["currency"] == "USD"

    def test_filename_is_sanitized(self, client: TestClient, en_fixture_text: str) -> None:
        png = _png_bytes(en_fixture_text)
        response = client.post(
            "/extract-image",
            files={"file": ("../../etc/passwd.png", png, "image/png")},
        )
        assert response.status_code == 200
        assert response.json()["filename"] == "passwd.png"

    def test_invalid_image_returns_400(self, client: TestClient) -> None:
        response = client.post(
            "/extract-image",
            files={"file": ("note.png", b"not an image at all", "image/png")},
        )
        assert response.status_code == 400
        assert "decode image" in response.json()["detail"].lower()

    def test_empty_file_returns_400(self, client: TestClient) -> None:
        response = client.post(
            "/extract-image",
            files={"file": ("empty.png", b"", "image/png")},
        )
        assert response.status_code == 400
        assert "empty" in response.json()["detail"].lower()

    def test_unsupported_content_type_returns_415(self, client: TestClient) -> None:
        response = client.post(
            "/extract-image",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert response.status_code == 415

    def test_oversized_upload_returns_413(self, en_fixture_text: str) -> None:
        client = TestClient(create_app(FixtureTextBackend(en_fixture_text), max_upload_bytes=100))
        response = client.post(
            "/extract-image",
            files={"file": ("big.png", b"x" * 200, "image/png")},
        )
        assert response.status_code == 413

    def test_unavailable_backend_returns_503(self) -> None:
        png = _png_bytes("Vendor: Test\nTotal: $10.00")
        client = TestClient(create_app(UnavailableBackend()))
        response = client.post(
            "/extract-image",
            files={"file": ("receipt.png", png, "image/png")},
        )
        assert response.status_code == 503
        assert "not available" in response.json()["detail"]

    def test_runtime_ocr_error_returns_503(self) -> None:
        png = _png_bytes("Vendor: Test\nTotal: $10.00")
        client = TestClient(create_app(FailingBackend()))
        response = client.post(
            "/extract-image",
            files={"file": ("receipt.png", png, "image/png")},
        )
        assert response.status_code == 503
        assert "crashed spectacularly" in response.json()["detail"]
