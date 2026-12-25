from __future__ import annotations

from decimal import Decimal

import pytest

from invoice_ocr.normalize import (
    detect_currency,
    extract_amounts,
    fold_arabic_variants,
    normalize_digits,
    normalize_text,
    parse_amount,
)


class TestDigits:
    def test_persian_digits(self) -> None:
        assert normalize_digits("۰۱۲۳۴۵۶۷۸۹") == "0123456789"

    def test_arabic_indic_digits(self) -> None:
        assert normalize_digits("٠١٢٣٤٥٦٧٨٩") == "0123456789"

    def test_mixed_text(self) -> None:
        assert normalize_digits("فاکتور ۱۲۳ و ٤٥٦") == "فاکتور 123 و 456"

    def test_empty(self) -> None:
        assert normalize_digits("") == ""


class TestTextNormalization:
    def test_persian_separators_and_spaces(self) -> None:
        text = "  جمع کل   ۱٬۳۷۵٬۰۰۰   ریال  "
        assert normalize_text(text) == "جمع کل 1,375,000 ریال"

    def test_decimal_separator(self) -> None:
        assert normalize_text("مبلغ ۱۲٬۳۴۵٫۶۷") == "مبلغ 12,345.67"

    def test_drops_blank_lines_and_handles_crlf(self) -> None:
        text = "Line one\r\n\r\n  Line   two  \r\n\r\n"
        assert normalize_text(text) == "Line one\nLine two"

    def test_removes_bidi_marks_and_zwnj(self) -> None:
        text = "\u200fTotal\u200e: \u202a$10.00\u202c\nجمع\u200cکل"
        normalized = normalize_text(text)
        assert normalized == "Total: $10.00\nجمع کل"
        assert "\u200f" not in normalized
        assert "\u200c" not in normalized

    def test_empty(self) -> None:
        assert normalize_text("") == ""

    def test_fold_arabic_variants_is_length_preserving(self) -> None:
        source = "كتاب مدرسة على"
        folded = fold_arabic_variants(source)
        assert len(folded) == len(source)
        assert folded == "کتاب مدرسه علی"


class TestCurrencyDetection:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("Total $129.60", "USD"),
            ("Total 129.60 USD", "USD"),
            ("Total €22.20", "EUR"),
            ("Total 22.20 EUR", "EUR"),
            ("Total £15.00", "GBP"),
            ("جمع کل ۱٬۳۷۵٬۰۰۰ ریال", "IRR"),
            ("قابل پرداخت ۴۹۵٬۰۰۰ تومان", "TOMAN"),
            ("قابل پرداخت ۴۹۵٬۰۰۰ تومن", "TOMAN"),
            ("Total 500 Toman", "TOMAN"),
            ("Total 5000 IRR", "IRR"),
            ("no currency mentioned", None),
            ("", None),
        ],
    )
    def test_detect_currency(self, text: str, expected: str | None) -> None:
        assert detect_currency(text) == expected

    def test_earliest_currency_wins(self) -> None:
        assert detect_currency("Total: 500 Toman (paid in IRR at parity)") == "TOMAN"


class TestParseAmount:
    @pytest.mark.parametrize(
        ("token", "expected"),
        [
            ("1,234.56", "1234.56"),
            ("1.234,56", "1234.56"),
            ("1,234", "1234"),
            ("12,50", "12.50"),
            ("1.234", "1234"),
            ("0.500", "0.5"),
            ("1 234 567", "1234567"),
            ("$120.00", "120.00"),
            ("€18.50", "18.50"),
            ("۱٬۲۵۰٬۰۰۰ ریال", "1250000"),
            ("۴۹۵٬۰۰۰ تومان", "495000"),
            ("١٢٣٫٤٥", "123.45"),
            ("(12.50)", "-12.50"),
            ("-50.00", "-50.00"),
            ("50-", "-50.00"),
            ("+15", "15"),
            ("N/A", None),
            ("", None),
            ("abc", None),
            ("2026-03-14", None),
        ],
    )
    def test_parse_amount(self, token: str, expected: str | None) -> None:
        result = parse_amount(token)
        if expected is None:
            assert result is None
        else:
            assert result == Decimal(expected)


class TestExtractAmounts:
    def test_line_skips_percentage(self) -> None:
        assert extract_amounts("Tax (8%) $9.60") == [Decimal("9.60")]

    def test_negative_with_currency_before_or_after_sign(self) -> None:
        assert extract_amounts("Total: -$50.00") == [Decimal("-50.00")]
        assert extract_amounts("Total: $-50.00") == [Decimal("-50.00")]

    def test_multiple_numbers_last_is_amount(self) -> None:
        values = extract_amounts("Subtotal (3 items) $120.00")
        assert values[-1] == Decimal("120.00")

    def test_no_amount(self) -> None:
        assert extract_amounts("Total N/A") == []

    def test_persian_currency_suffix(self) -> None:
        assert extract_amounts("جمع کل ۱٬۳۷۵٬۰۰۰ ریال") == [Decimal("1375000")]

    def test_space_before_percent(self) -> None:
        assert extract_amounts("VAT 9 % $9.00") == [Decimal("9.00")]
