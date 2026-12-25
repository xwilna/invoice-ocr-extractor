"""Field-level evaluation on the rendered synthetic sample fixtures.

Metrics are **measured on rendered sample fixtures** (clean, programmatically
generated images), not on real scanned receipts. When the default
``fixture`` text-layer backend is used, the rendered source text is replayed as
the OCR input: this evaluates preprocessing execution, normalization, field
parsing, schema validation and warning logic, but NOT Tesseract recognition
accuracy. Pass ``--backend tesseract`` (with Tesseract installed) to measure the
full image-to-JSON pipeline.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .normalize import normalize_text
from .ocr import OCRBackend, OCRUnavailableError, TesseractOCRBackend
from .parser import InvoiceData, parse_invoice
from .preprocess import load_image, preprocess_image

FIELDS: tuple[str, ...] = (
    "vendor",
    "invoice_number",
    "date",
    "currency",
    "subtotal",
    "tax",
    "total",
)
NUMERIC_FIELDS = frozenset({"subtotal", "tax", "total"})

EVALUATION_SCOPE = (
    "Measured on programmatically rendered, clean synthetic sample fixtures. "
    "With ocr_backend == 'fixture_text', the rendered source text is replayed as "
    "the OCR input: these metrics measure preprocessing execution, normalization, "
    "parsing, schema validation and warning checks — not real-world receipt "
    "accuracy and not Tesseract recognition accuracy."
)


def _canonical_text(value: Any) -> str:
    return re.sub(r"\s+", " ", normalize_text(str(value))).strip().casefold()


def values_match(field: str, predicted: Any, expected: Any) -> bool:
    """Exact match for string fields; exact numeric match for money fields."""
    if predicted is None or expected is None:
        return False
    if field in NUMERIC_FIELDS:
        try:
            return Decimal(str(predicted)) == Decimal(str(expected))
        except InvalidOperation:
            return False
    return _canonical_text(predicted) == _canonical_text(expected)


def score_prediction(pred: InvoiceData, truth_fields: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Score one prediction against ground-truth fields (TP/FP/FN per field)."""
    scores: dict[str, dict[str, Any]] = {}
    for field in FIELDS:
        expected = truth_fields.get(field)
        predicted = getattr(pred, field)
        exp_present = expected is not None and str(expected).strip() != ""
        pred_present = predicted is not None and str(predicted).strip() != ""
        match = bool(exp_present and pred_present and values_match(field, predicted, expected))
        if match:
            status = "tp"
        elif exp_present and pred_present:
            status = "fp_fn"
        elif pred_present:
            status = "fp"
        elif exp_present:
            status = "fn"
        else:
            status = "tn"
        scores[field] = {
            "expected": None if expected is None else str(expected),
            "predicted": None if predicted is None else str(predicted),
            "match": match,
            "status": status,
            "tp": int(match),
            "fp": int(pred_present and not match),
            "fn": int(exp_present and not match),
        }
    return scores


def _precision_recall_f1(tp: int, fp: int, fn: int) -> dict[str, float]:
    if tp + fp == 0:
        precision = 1.0 if tp + fn == 0 else 0.0
    else:
        precision = tp / (tp + fp)
    recall = 1.0 if tp + fn == 0 else tp / (tp + fn)
    f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def aggregate_scores(per_fixture_scores: list[dict[str, dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    """Aggregate per-fixture TP/FP/FN into per-field precision/recall/F1."""
    metrics: dict[str, dict[str, Any]] = {}
    for field in FIELDS:
        tp = sum(scores[field]["tp"] for scores in per_fixture_scores)
        fp = sum(scores[field]["fp"] for scores in per_fixture_scores)
        fn = sum(scores[field]["fn"] for scores in per_fixture_scores)
        metrics[field] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "support": tp + fn,
            **_precision_recall_f1(tp, fp, fn),
        }
    return metrics


def aggregate_overall(per_fixture_scores: list[dict[str, dict[str, Any]]]) -> dict[str, Any]:
    """Micro-averaged metrics across all fields and fixtures."""
    tp = sum(scores[field]["tp"] for scores in per_fixture_scores for field in FIELDS)
    fp = sum(scores[field]["fp"] for scores in per_fixture_scores for field in FIELDS)
    fn = sum(scores[field]["fn"] for scores in per_fixture_scores for field in FIELDS)
    return {"tp": tp, "fp": fp, "fn": fn, "support": tp + fn, **_precision_recall_f1(tp, fp, fn)}


def edit_distance(a: str, b: str) -> int:
    """Levenshtein edit distance (works on strings or lists of tokens)."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    previous = list(range(len(b) + 1))
    for i, item_a in enumerate(a, 1):
        current = [i]
        for j, item_b in enumerate(b, 1):
            cost = 0 if item_a == item_b else 1
            current.append(
                min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost)
            )
        previous = current
    return previous[-1]


def char_error_rate(prediction: str, reference: str) -> float:
    """Character error rate = Levenshtein(chars) / len(reference chars)."""
    pred = normalize_text(prediction)
    ref = normalize_text(reference)
    if not ref:
        return 0.0 if not pred else float(len(pred))
    return edit_distance(pred, ref) / len(ref)


def word_error_rate(prediction: str, reference: str) -> float:
    """Word error rate = Levenshtein(words) / len(reference words)."""
    pred = normalize_text(prediction).split()
    ref = normalize_text(reference).split()
    if not ref:
        return 0.0 if not pred else float(len(pred))
    return edit_distance(pred, ref) / len(ref)


def load_fixture_specs(fixtures_dir: Path) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    for path in sorted(fixtures_dir.glob("*.json")):
        if path.name == "manifest.json":
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if "fields" not in data or "fixture_id" not in data:
            continue
        specs.append(data)
    specs.sort(key=lambda item: item["fixture_id"])
    return specs


def _resolve_backend(
    backend: OCRBackend | str | None, lang: str
) -> tuple[OCRBackend | None, str]:
    if backend is None or backend == "fixture":
        return None, "fixture_text"
    if backend == "tesseract":
        tesseract = TesseractOCRBackend(lang=lang)
        if not tesseract.is_available():
            reason = tesseract.availability_error() or "unavailable"
            raise OCRUnavailableError(
                f"Tesseract backend requested but not available: {reason}. "
                "Install `tesseract-ocr` (+ `tesseract-ocr-fas`) or use `--backend fixture`."
            )
        return tesseract, "tesseract"
    if isinstance(backend, str):
        raise ValueError(f"Unknown backend: {backend!r} (expected 'fixture' or 'tesseract')")
    if not backend.is_available():
        raise OCRUnavailableError(f"OCR backend '{backend.name}' is not available")
    return backend, backend.name


def run_evaluation(
    fixtures_dir: Path | str,
    *,
    backend: OCRBackend | str | None = None,
    output_path: Path | str | None = None,
    lang: str = "eng+fas",
) -> dict[str, Any]:
    """Evaluate the pipeline against all fixture specs in ``fixtures_dir``."""
    fixtures_path = Path(fixtures_dir)
    specs = load_fixture_specs(fixtures_path)
    if not specs:
        raise FileNotFoundError(f"No fixture specs (*.json with 'fields') found in {fixtures_path}")

    ocr_backend, backend_mode = _resolve_backend(backend, lang)

    per_fixture: list[dict[str, Any]] = []
    total_char_error = 0.0
    total_word_error = 0.0
    exact_text_matches = 0
    warning_checks_total = 0
    warning_checks_failed = 0

    for spec in specs:
        fixture_id = spec["fixture_id"]
        reference_text = (fixtures_path / spec["text_file"]).read_text(encoding="utf-8")
        image = load_image(fixtures_path / spec["image"])
        processed = preprocess_image(image)

        if ocr_backend is None:
            ocr_text = reference_text
        else:
            ocr_text = ocr_backend.extract_text(processed)

        invoice = parse_invoice(ocr_text)
        field_scores = score_prediction(invoice, spec["fields"])

        cer = char_error_rate(invoice.raw_text, reference_text)
        wer = word_error_rate(invoice.raw_text, reference_text)
        total_char_error += cer
        total_word_error += wer
        if invoice.raw_text == normalize_text(reference_text):
            exact_text_matches += 1

        missing_warnings: list[str] = []
        for substring in spec.get("expected_warning_substrings", []):
            warning_checks_total += 1
            if not any(substring in warning for warning in invoice.warnings):
                warning_checks_failed += 1
                missing_warnings.append(substring)

        per_fixture.append(
            {
                "fixture_id": fixture_id,
                "description": spec.get("description", ""),
                "language": spec.get("language", ""),
                "fields": field_scores,
                "warnings": invoice.warnings,
                "missing_expected_warnings": missing_warnings,
                "char_error_rate": round(cer, 4),
                "word_error_rate": round(wer, 4),
                "confidence": invoice.confidence,
            }
        )

    per_fixture_scores = [item["fields"] for item in per_fixture]
    metrics = aggregate_scores(per_fixture_scores)
    overall = aggregate_overall(per_fixture_scores)
    macro_f1 = round(sum(metrics[field]["f1"] for field in FIELDS) / len(FIELDS), 4)

    report: dict[str, Any] = {
        "evaluation_scope": EVALUATION_SCOPE,
        "label": "Measured on rendered sample fixtures (clean synthetic)",
        "ocr_backend": backend_mode,
        "tesseract_available": TesseractOCRBackend().is_available(),
        "fixture_count": len(specs),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "metrics": {
            "fields": metrics,
            "macro_f1": macro_f1,
            "overall": overall,
        },
        "text_layer": {
            "cer": round(total_char_error / len(specs), 4),
            "wer": round(total_word_error / len(specs), 4),
            "exact_matches": exact_text_matches,
        },
        "warning_checks": {
            "total": warning_checks_total,
            "failed": warning_checks_failed,
        },
        "per_fixture": per_fixture,
    }

    if output_path is not None:
        out_path = Path(output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate invoice extraction on fixtures")
    parser.add_argument("--fixtures", default="fixtures", help="Fixtures directory")
    parser.add_argument("--out", default="eval_report.json", help="Output report path")
    parser.add_argument(
        "--backend",
        choices=("fixture", "tesseract"),
        default="fixture",
        help="'fixture' replays rendered text layer; 'tesseract' runs real OCR",
    )
    parser.add_argument("--lang", default="eng+fas", help="Tesseract language(s)")
    args = parser.parse_args(argv)

    try:
        report = run_evaluation(
            args.fixtures,
            backend=args.backend,
            output_path=args.out,
            lang=args.lang,
        )
    except (FileNotFoundError, OCRUnavailableError, ValueError) as exc:
        print(f"Evaluation failed: {exc}", file=sys.stderr)
        return 2

    metrics = report["metrics"]
    overall = metrics["overall"]
    text_layer = report["text_layer"]
    warning_checks = report["warning_checks"]
    print(f"Evaluated {report['fixture_count']} fixtures (backend={report['ocr_backend']})")
    print(
        f"macro F1: {metrics['macro_f1']:.4f} | overall F1: {overall['f1']:.4f} | "
        f"CER: {text_layer['cer']:.4f} | WER: {text_layer['wer']:.4f}"
    )
    print(
        f"warning checks: {warning_checks['total'] - warning_checks['failed']}/"
        f"{warning_checks['total']} passed"
    )
    print(f"Report written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
