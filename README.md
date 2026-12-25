# Invoice OCR Extractor

[![CI](https://github.com/xwilna/invoice-ocr-extractor/actions/workflows/ci.yml/badge.svg)](https://github.com/xwilna/invoice-ocr-extractor/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

An end-to-end **Invoice & Receipt OCR → structured JSON** pipeline, exposed as a **FastAPI** REST service with a minimal upload UI, a pluggable OCR backend (Tesseract in production), Persian/Arabic digit normalization, Pydantic-validated output, and an honest field-level evaluation harness.

> **Evaluation honesty note:** All metrics in this repository are **measured on programmatically rendered, clean synthetic sample fixtures** — not real scanned receipts. See [Evaluation](#evaluation) for exactly what is and is not measured.

---

## Pipeline

```
┌──────────────┐   ┌─────────────────────┐   ┌──────────────────────┐   ┌──────────────────────┐
│ Image upload │──▶│ preprocess.py        │──▶│ ocr.py (OCRBackend)  │──▶│ normalize.py          │
│ PNG/JPG/...  │   │ deskew → resize →    │   │ TesseractOCRBackend  │   │ ۰-۹ / ٠-٩ → 0-9,      │
└──────────────┘   │ grayscale →          │   │ (or Fixture backend  │   │ ٫ ٬ → . ,,             │
                   │ autocontrast / Otsu  │   │  for deterministic   │   │ bidi marks, spaces,   │
                   └─────────────────────┘   │  tests)              │   │ IRR/USD/EUR/TOMAN     │
                                             └──────────────────────┘   └──────────┬───────────┘
                                                                                    │
┌──────────────────────┐   ┌──────────────────────┐   ┌────────────────────────────▼───────────┐
│ JSON response / UI   │◀──│ api.py (FastAPI)      │◀──│ parser.py → InvoiceData (Pydantic)      │
│ /extract-image       │   │ /health, /,           │   │ vendor, invoice_number, date, currency, │
│ /extract-text        │   │ docs at /docs         │   │ subtotal, tax, total, confidence,       │
└──────────────────────┘   └──────────────────────┘   │ warnings                                │
                                                      └─────────────────────────────────────────┘
```

---

## Features

- **Image preprocessing** (`preprocess.py`): optional projection-profile deskew, LANCZOS resize to a target width, grayscale, autocontrast, fixed or Otsu thresholding, optional median denoise — pure Pillow + NumPy (no OpenCV).
- **Pluggable OCR** (`ocr.py`): clean `OCRBackend` protocol with:
  - `TesseractOCRBackend` — production backend via `pytesseract`, checks the `tesseract` binary explicitly and raises a clear `OCRUnavailableError` with install instructions when missing.
  - `FixtureTextBackend` — deterministic text replay for tests/demos only; never silently used as an OCR fallback.
- **Persian / Arabic normalization** (`normalize.py`): Persian (`۰-۹`) and Arabic-Indic (`٠-٩`) digits → ASCII, `٬`/`٫` separators, bidi marks/ZWNJ cleanup, US/European/Persian amount parsing, currency normalization (`USD`, `EUR`, `GBP`, `IRR`, `TOMAN` from `$`, `€`, `£`, `ریال`, `تومان`).
- **Structured extraction** (`parser.py`): English + Persian field parser returning a validated Pydantic `InvoiceData` with **explicit warnings** for missing fields, malformed totals, conflicting values, arithmetic mismatches (`subtotal + tax ≠ total`), negative totals, ambiguous dates, and Jalali (Solar Hijri) dates.
- **Field-level evaluation** (`evaluate.py`): exact / numeric-match Precision, Recall, F1 (micro + macro), CER/WER helpers, and warning-flag checks, written to `eval_report.json`.
- **FastAPI service** (`api.py`): `/health`, `/extract-text`, `/extract-image` (multipart upload), Swagger docs at `/docs`, and a self-contained HTML demo page at `/`.
- **Docker & CI**: `Dockerfile` installs `tesseract-ocr` + `tesseract-ocr-fas`; GitHub Actions runs `pytest`, the fixture evaluation, and a Docker build + smoke test.

---

## Quickstart

### Local

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Optional system dependency for image OCR (production backend):
# Debian/Ubuntu: sudo apt-get install tesseract-ocr tesseract-ocr-fas
# macOS:         brew install tesseract
uvicorn invoice_ocr.api:app --reload
```

Open <http://127.0.0.1:8000/> for the demo UI or <http://127.0.0.1:8000/docs> for Swagger.

> The service starts fine without Tesseract: `/extract-text` and the demo page's text parser work; `/extract-image` returns **503** with an actionable message telling you to install `tesseract-ocr` (and `/health` reports `tesseract_available: false`).

### Docker

```bash
docker build -t invoice-ocr-extractor .
docker run --rm -p 8000:8000 invoice-ocr-extractor
```

The image bundles `tesseract-ocr`, `tesseract-ocr-fas` (Persian), and `INVOICE_OCR_LANG=eng+fas`.

---

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Minimal HTML demo page (image upload + text paste) |
| `GET` | `/health` | Service status and OCR backend availability |
| `GET` | `/docs` | OpenAPI / Swagger UI |
| `POST` | `/extract-text` | Normalize and parse raw invoice text (`{"text": "..."}`) |
| `POST` | `/extract-image` | Preprocess + OCR + parse an uploaded image (`multipart/form-data`, field `file`, max 10 MB) |

### `POST /extract-text`

```bash
curl -s http://127.0.0.1:8000/extract-text \
  -H "Content-Type: application/json" \
  -d '{"text": "Vendor: Acme Office Supply LLC\nInvoice No: INV-2026-0042\nDate: 2026-03-14\nSubtotal $240.00\nTax (8%) $19.20\nTotal $259.20"}'
```

```json
{
  "normalized_text": "Vendor: Acme Office Supply LLC\nInvoice No: INV-2026-0042\nDate: 2026-03-14\nSubtotal $240.00\nTax (8%) $19.20\nTotal $259.20",
  "invoice": {
    "vendor": "Acme Office Supply LLC",
    "invoice_number": "INV-2026-0042",
    "date": "2026-03-14",
    "currency": "USD",
    "subtotal": 240.0,
    "tax": 19.2,
    "total": 259.2,
    "confidence": 1.0,
    "raw_text": "Vendor: Acme Office Supply LLC\nInvoice No: INV-2026-0042\nDate: 2026-03-14\nSubtotal $240.00\nTax (8%) $19.20\nTotal $259.20",
    "warnings": []
  }
}
```

Persian example:

```bash
curl -s http://127.0.0.1:8000/extract-text \
  -H "Content-Type: application/json" \
  -d '{"text": "فروشنده: دفتر خدمات فنی آریا\nشماره فاکتور: ۰۰۴۲\nتاریخ: ۱۴۰۴/۰۹/۲۴\nجمع جزء ۴۵۰٬۰۰۰ تومان\nمالیات ۴۵٬۰۰۰ تومان\nقابل پرداخت ۴۹۵٬۰۰۰ تومان"}'
```

Returns `currency: "TOMAN"`, `total: 495000.0`, `date: "1404/09/24"`, and a warning noting the date appears to be Jalali and was kept as a normalized string.

### `POST /extract-image`

```bash
curl -s -X POST http://127.0.0.1:8000/extract-image \
  -F "file=@fixtures/inv_us_001.png"
```

```json
{
  "backend": "tesseract",
  "filename": "inv_us_001.png",
  "invoice": {
    "vendor": "Acme Office Supply LLC",
    "invoice_number": "INV-2026-0042",
    "date": "2026-03-14",
    "currency": "USD",
    "subtotal": 240.0,
    "tax": 19.2,
    "total": 259.2,
    "confidence": 1.0,
    "raw_text": "...",
    "warnings": []
  }
}
```

Error responses: `400` invalid/empty image, `413` file too large, `415` unsupported content type, `503` OCR backend unavailable (e.g. Tesseract binary missing).

> The `backend` field says `"tesseract"` only when the real binary ran; in tests with an injected fixture backend it is `"fixture_text"`.

---

## Normalization & parsing details

| Input | Normalized |
|---|---|
| `۱۲۳۴۵۶۷۸۹۰`, `١٢٣٤٥٦٧٨٩٠` | `1234567890` |
| `۱٬۳۷۵٬۰۰۰ ریال` | `1,375,000 ریال` → `1375000`, currency `IRR` |
| `۴۹۵٬۰۰۰ تومان` | `495,000 تومان` → `495000`, currency `TOMAN` |
| `€18.50`, `18.50 EUR` | `18.50`, currency `EUR` |
| `$259.20` | `259.20`, currency `USD` |
| `14/04/2026` | `2026-04-14` (DD/MM resolved because 14 > 12) |
| `03/04/2026` | `2026-04-03` + warning `ambiguous date ...; assumed DD/MM/YYYY` |
| `1404/09/24` | `1404/09/24` + warning it looks like a Jalali date (no Gregorian conversion) |

Supported labels include English (`Vendor`, `Invoice No`, `Receipt #`, `Date`, `Subtotal`, `Tax`/`VAT`/`GST`, `Total`/`Amount Due`) and Persian (`فروشنده`, `شماره فاکتور`, `تاریخ`, `جمع جزء`, `مالیات`, `جمع کل`, `قابل پرداخت`).

**Confidence heuristic:** `confidence` is weighted field completeness (vendor 0.15, invoice_number 0.15, date 0.15, currency 0.10, subtotal 0.10, tax 0.10, total 0.25) minus 0.05 per consistency/parse warning, clamped to `[0, 1]`. It is **not** a calibrated probability and not Tesseract word confidence.

---

## Evaluation

**What is measured here:** field-level exact/numeric-match Precision, Recall, and F1 across `vendor`, `invoice_number`, `date`, `currency`, `subtotal`, `tax`, `total` on **7 programmatically rendered, clean synthetic fixtures** (`fixtures/`: 5 English/EU, 2 Persian; USD, EUR, IRR, TOMAN; includes missing-tax, malformed-total, arithmetic-mismatch, Jalali-date, and ambiguous-warning cases).

**What is NOT measured when `--backend fixture` is used:** Tesseract recognition accuracy on real scans. In this mode the rendered fixture text layer (`*.txt`) is replayed as OCR input, so the numbers verify preprocessing execution, digit/separator normalization, field parsing, Pydantic validation, and warning logic. CER/WER are reported as `0.0` because the text layer is replayed verbatim — not because OCR is perfect.

Measured results on this repository's rendered sample fixtures (local run, Python 3.12, Tesseract **not installed** → `ocr_backend: fixture_text`):

| Field | Support | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| vendor | 7 | 1.0000 | 1.0000 | 1.0000 |
| invoice_number | 7 | 1.0000 | 1.0000 | 1.0000 |
| date | 7 | 1.0000 | 1.0000 | 1.0000 |
| currency | 7 | 1.0000 | 1.0000 | 1.0000 |
| subtotal | 7 | 1.0000 | 1.0000 | 1.0000 |
| tax | 6 | 1.0000 | 1.0000 | 1.0000 |
| total | 6 | 1.0000 | 1.0000 | 1.0000 |
| **Overall (micro)** | **47** | **1.0000** | **1.0000** | **1.0000** |

- Macro F1: **1.0000**
- CER / WER (text layer, fixture replay): **0.0000 / 0.0000** (exact matches 7/7)
- Expected-warning checks: **4/4 passed** (Jalali note, missing tax, malformed total, arithmetic mismatch)
- Full report: [`eval_report.json`](eval_report.json)

Labels in the report itself state: *“Measured on rendered sample fixtures (clean synthetic)”*.

### Reproduce

```bash
# Fixture text-layer evaluation (works without Tesseract)
python -m invoice_ocr.evaluate --fixtures fixtures --out eval_report.json --backend fixture

# Real image → OCR → JSON evaluation (requires tesseract + tesseract-ocr-fas)
python -m invoice_ocr.evaluate --fixtures fixtures --out eval_tesseract.json --backend tesseract

# Regenerate synthetic fixtures
python -m invoice_ocr.fixtures --out fixtures
```

---

## Tests

```bash
pytest -q
```

Local result (no Tesseract binary in the build environment): **149 passed, 1 skipped**. The skipped test is the "available Tesseract backend" smoke test; in CI and Docker, where `tesseract-ocr` is installed, it executes and the "missing binary" test is skipped instead. Coverage includes:

- Persian/Arabic digit & separator normalization, currency detection, amount parsing (US / European / Persian formats, negatives, percent exclusion)
- English & Persian invoice parsing, missing tax, malformed total, arithmetic mismatch, conflicting totals, negative total, Tax-ID guard, vendor fallback, date formats (incl. ambiguous/invalid/Jalali)
- Pydantic validation & JSON money serialization
- Image preprocessing (grayscale, resize, fixed/Otsu threshold, deskew, RGBA flattening, decode errors)
- OCR backend protocol & missing-Tesseract error message
- F1 math on hand-computed TP/FP/FN cases, CER/WER, evaluation CLI, report schema
- FastAPI endpoints via `TestClient`: health, demo page, `/extract-text`, `/extract-image`, 400/413/415/422/503 error paths, filename sanitization

---

## Project structure

```
invoice-ocr-extractor/
├── src/invoice_ocr/
│   ├── preprocess.py      # grayscale, autocontrast, resize, threshold/otsu, deskew, denoise
│   ├── ocr.py             # OCRBackend protocol, TesseractOCRBackend, FixtureTextBackend
│   ├── normalize.py       # digits, separators, whitespace, currency, parse_amount
│   ├── parser.py          # label-based field extraction → InvoiceData (Pydantic) + warnings
│   ├── evaluate.py        # field-level P/R/F1, CER/WER, fixture runner, CLI
│   ├── fixtures.py        # synthetic fixture specs + Pillow renderer + writer
│   ├── demo_page.py       # self-contained HTML demo page at /
│   └── api.py             # FastAPI app + create_app(backend) factory
├── fixtures/              # rendered synthetic PNGs + .txt text layers + ground-truth JSON
├── tests/                 # pytest suite
├── scripts/generate_fixtures.py
├── eval_report.json       # measured on rendered sample fixtures
├── Dockerfile
├── .github/workflows/ci.yml
├── pyproject.toml / requirements.txt / requirements-dev.txt
└── README.md
```

---

## Limitations (honest)

- **Synthetic fixtures only:** No real scanned/photographed receipts are included. Real-world OCR error rates will be higher; run `--backend tesseract` on your own images to measure them.
- **Rule-based field parser:** Label/regex driven for common invoice layouts; multi-column PDFs, rotated cells, line-item tables, and tax-inclusive price breakdowns are out of scope.
- **No line-item extraction:** Only header-level fields (`vendor`, `invoice_number`, `date`, `currency`, `subtotal`, `tax`, `total`).
- **Jalali dates are not converted:** Dates that look Solar Hijri are kept as normalized `YYYY/MM/DD` strings with a warning; no Jalali→Gregorian conversion is applied.
- **Confidence is a heuristic** (completeness + warnings), not a calibrated probability.
- **Docker image not built in the local sandbox** (no Docker daemon available here); the Dockerfile and CI build/smoke-job are provided, and the fixture rendering uses FreeFont/DejaVu fonts installed in the image.
- **Persian fixture rendering:** images are shaped with optional `arabic-reshaper` + `python-bidi` for display; without those packages Pillow draws disconnected glyphs. Evaluation always uses the canonical `.txt` text layer, so shaping never affects metrics.

---

## License

MIT © Ilya (@xwilna)
