from __future__ import annotations

import json
from pathlib import Path

import pytest

from invoice_ocr import evaluate
from invoice_ocr.evaluate import (
    FIELDS,
    aggregate_overall,
    aggregate_scores,
    char_error_rate,
    edit_distance,
    run_evaluation,
    score_prediction,
    values_match,
    word_error_rate,
)
from invoice_ocr.ocr import OCRUnavailableError
from invoice_ocr.parser import InvoiceData, parse_invoice


def _prediction(total: str | None = None) -> InvoiceData:
    from decimal import Decimal

    return InvoiceData(
        total=None if total is None else Decimal(total),
        confidence=0.5,
    )


class TestValueMatching:
    def test_numeric_exact(self) -> None:
        assert values_match("total", "240.0", "240.00") is True
        assert values_match("total", "240.01", "240.00") is False
        assert values_match("total", None, "240.00") is False

    def test_string_normalized_exact(self) -> None:
        assert values_match("vendor", "  Acme   Office  ", "acme office") is True
        assert values_match("vendor", "Acme", "Acme LLC") is False

    def test_persian_digits_in_string_fields(self) -> None:
        assert values_match("invoice_number", "ف-۱۴۰۵-۱۷", "ف-1405-17") is True


class TestMetricsMath:
    def test_field_precision_recall_f1(self) -> None:
        truths = [
            ({"total": "100"}, _prediction("100")),  # TP
            ({"total": "200"}, _prediction("250")),  # FP + FN
            ({"total": "300"}, _prediction(None)),  # FN
        ]
        scores = [score_prediction(pred, truth) for truth, pred in truths]
        metrics = aggregate_scores(scores)

        total = metrics["total"]
        assert (total["tp"], total["fp"], total["fn"]) == (1, 1, 2)
        assert total["support"] == 3
        assert total["precision"] == 0.5
        assert total["recall"] == pytest.approx(0.3333, abs=1e-4)
        assert total["f1"] == pytest.approx(0.4, abs=1e-4)

    def test_overall_micro_average(self) -> None:
        first = parse_invoice("").model_copy(
            update={"total": _prediction("100").total, "vendor": "Acme", "confidence": 1.0}
        )
        second = parse_invoice("").model_copy(
            update={"total": _prediction("250").total, "vendor": "Beta", "confidence": 1.0}
        )
        scores = [
            score_prediction(first, {"total": "100", "vendor": "Acme"}),
            score_prediction(second, {"total": "200", "vendor": "Beta"}),
        ]
        overall = aggregate_overall(scores)
        assert overall["tp"] == 3  # total(1st) + vendor(1st) + vendor(2nd)
        assert overall["fp"] == 1  # total(2nd) mismatch
        assert overall["fn"] == 1  # total(2nd) mismatch
        assert overall["precision"] == 0.75
        assert overall["recall"] == 0.75
        assert overall["f1"] == 0.75

    def test_no_support_fields_are_neutral(self) -> None:
        scores = [score_prediction(_prediction("100"), {"total": "100"})]
        metrics = aggregate_scores(scores)
        assert metrics["total"]["f1"] == 1.0
        assert metrics["vendor"]["support"] == 0
        assert metrics["vendor"]["f1"] == 1.0

    def test_false_positive_only(self) -> None:
        pred = parse_invoice("").model_copy(update={"vendor": "Ghost", "confidence": 1.0})
        scores = [score_prediction(pred, {"vendor": None})]
        metrics = aggregate_scores(scores)
        assert (metrics["vendor"]["tp"], metrics["vendor"]["fp"], metrics["vendor"]["fn"]) == (0, 1, 0)
        assert metrics["vendor"]["precision"] == 0.0
        assert metrics["vendor"]["recall"] == 1.0
        assert metrics["vendor"]["f1"] == 0.0

    def test_false_negative_only(self) -> None:
        scores = [score_prediction(_prediction(None), {"total": "50"})]
        metrics = aggregate_scores(scores)
        assert (metrics["total"]["tp"], metrics["total"]["fp"], metrics["total"]["fn"]) == (0, 0, 1)
        assert metrics["total"]["precision"] == 0.0
        assert metrics["total"]["recall"] == 0.0
        assert metrics["total"]["f1"] == 0.0


class TestErrorRates:
    def test_edit_distance(self) -> None:
        assert edit_distance("kitten", "sitting") == 3
        assert edit_distance("", "abc") == 3
        assert edit_distance("abc", "") == 3
        assert edit_distance("same", "same") == 0

    def test_cer(self) -> None:
        assert char_error_rate("cat", "cat") == 0.0
        assert char_error_rate("cot", "cat") == pytest.approx(1 / 3)
        assert char_error_rate("", "abcd") == 1.0

    def test_wer(self) -> None:
        assert word_error_rate("hello world", "hello world") == 0.0
        assert word_error_rate("hello wrld", "hello world") == pytest.approx(0.5)
        assert word_error_rate("", "one two") == 1.0

    def test_error_rates_ignore_digit_variants(self) -> None:
        assert char_error_rate("Total ۱۲۳", "Total 123") == 0.0


class TestRunEvaluation:
    def test_fixture_evaluation(self, repo_fixtures_dir: Path) -> None:
        report = run_evaluation(repo_fixtures_dir)
        assert report["ocr_backend"] == "fixture_text"
        assert report["fixture_count"] == 7
        assert "rendered sample fixtures" in report["label"].lower()
        assert "not real-world receipt accuracy" in report["evaluation_scope"].lower()

        metrics = report["metrics"]
        assert metrics["macro_f1"] == 1.0
        assert metrics["overall"]["f1"] == 1.0
        for field in FIELDS:
            assert field in metrics["fields"]
            assert metrics["fields"][field]["f1"] == 1.0, field

        assert report["text_layer"]["cer"] == 0.0
        assert report["text_layer"]["wer"] == 0.0
        assert report["text_layer"]["exact_matches"] == 7
        assert report["warning_checks"]["total"] == 4
        assert report["warning_checks"]["failed"] == 0

    def test_report_written_to_disk(self, repo_fixtures_dir: Path, tmp_path: Path) -> None:
        output = tmp_path / "eval_report.json"
        report = run_evaluation(repo_fixtures_dir, output_path=output)
        loaded = json.loads(output.read_text(encoding="utf-8"))
        assert loaded["fixture_count"] == report["fixture_count"] == 7
        assert loaded["metrics"]["macro_f1"] == 1.0
        assert len(loaded["per_fixture"]) == 7

    def test_generated_fixtures_match_committed_results(self, generated_fixtures_dir: Path) -> None:
        report = run_evaluation(generated_fixtures_dir)
        assert report["metrics"]["macro_f1"] == 1.0
        assert report["warning_checks"]["failed"] == 0

    def test_tesseract_unavailable_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(evaluate.TesseractOCRBackend, "is_available", lambda self: False)
        monkeypatch.setattr(
            evaluate.TesseractOCRBackend,
            "availability_error",
            lambda self: "tesseract binary not found on PATH",
        )
        with pytest.raises(OCRUnavailableError, match="not available"):
            run_evaluation("fixtures", backend="tesseract")

    def test_unknown_backend_raises(self, repo_fixtures_dir: Path) -> None:
        with pytest.raises(ValueError, match="Unknown backend"):
            run_evaluation(repo_fixtures_dir, backend="nope")

    def test_missing_fixtures_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            run_evaluation(tmp_path)

    def test_cli_success(self, repo_fixtures_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        output = tmp_path / "cli_report.json"
        exit_code = evaluate.main(
            ["--fixtures", str(repo_fixtures_dir), "--out", str(output), "--backend", "fixture"]
        )
        captured = capsys.readouterr()
        assert exit_code == 0
        assert output.exists()
        assert "Evaluated 7 fixtures" in captured.out
        assert "macro F1: 1.0000" in captured.out

    def test_cli_missing_dir_returns_2(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        exit_code = evaluate.main(["--fixtures", str(tmp_path / "missing"), "--out", str(tmp_path / "x.json")])
        captured = capsys.readouterr()
        assert exit_code == 2
        assert "Evaluation failed" in captured.err
