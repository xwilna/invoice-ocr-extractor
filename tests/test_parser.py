from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from invoice_ocr.parser import InvoiceData, normalize_date, parse_invoice

EN_CLEAN = """\
ACME OFFICE SUPPLY LLC
Vendor: Acme Office Supply LLC
Invoice No: INV-2026-0042
Date: 2026-03-14
--------------------------------------------
Subtotal                                       $240.00
Tax (8%)                                        $19.20
Total                                          $259.20
"""

FA_IRR = """\
فروشگاه نمونه پارس
فروشنده: فروشگاه نمونه پارس
شماره فاکتور: ف-۱۴۰۵-۱۷
تاریخ: ۲۰۲۶/۰۵/۱۲
جمع جزء                              ۱٬۲۵۰٬۰۰۰ ریال
مالیات بر ارزش افزوده                   ۱۲۵٬۰۰۰ ریال
جمع کل                               ۱٬۳۷۵٬۰۰۰ ریال
"""

FA_TOMAN_JALALI = """\
فروشنده: دفتر خدمات فنی آریا
شماره فاکتور: ۰۰۴۲
تاریخ: ۱۴۰۴/۰۹/۲۴
جمع جزء                      ۴۵۰٬۰۰۰ تومان
مالیات                          ۴۵٬۰۰۰ تومان
قابل پرداخت                     ۴۹۵٬۰۰۰ تومان
"""


class TestCleanInvoices:
    def test_english_invoice(self) -> None:
        invoice = parse_invoice(EN_CLEAN)
        assert invoice.vendor == "Acme Office Supply LLC"
        assert invoice.invoice_number == "INV-2026-0042"
        assert invoice.date == "2026-03-14"
        assert invoice.currency == "USD"
        assert invoice.subtotal == Decimal("240.00")
        assert invoice.tax == Decimal("19.20")
        assert invoice.total == Decimal("259.20")
        assert invoice.warnings == []
        assert invoice.confidence == 1.0
        assert "Vendor: Acme Office Supply LLC" in invoice.raw_text

    def test_persian_irr_invoice_with_persian_digits(self) -> None:
        invoice = parse_invoice(FA_IRR)
        assert invoice.vendor == "فروشگاه نمونه پارس"
        assert invoice.invoice_number == "ف-1405-17"
        assert invoice.date == "2026-05-12"
        assert invoice.currency == "IRR"
        assert invoice.subtotal == Decimal("1250000")
        assert invoice.tax == Decimal("125000")
        assert invoice.total == Decimal("1375000")
        assert invoice.warnings == []
        assert invoice.confidence == 1.0
        assert "1,375,000" in invoice.raw_text

    def test_persian_toman_invoice_with_jalali_date(self) -> None:
        invoice = parse_invoice(FA_TOMAN_JALALI)
        assert invoice.vendor == "دفتر خدمات فنی آریا"
        assert invoice.invoice_number == "0042"
        assert invoice.date == "1404/09/24"
        assert invoice.currency == "TOMAN"
        assert invoice.subtotal == Decimal("450000")
        assert invoice.tax == Decimal("45000")
        assert invoice.total == Decimal("495000")
        assert any("Jalali" in warning for warning in invoice.warnings)
        assert invoice.confidence == 1.0

    def test_unknown_currency_warning(self) -> None:
        text = (
            "Vendor: Acme\nInvoice No: A-1\nDate: 2026-01-01\n"
            "Subtotal 10\nTax 1\nTotal 11\n"
        )
        invoice = parse_invoice(text)
        assert invoice.currency is None
        assert "missing field: currency" in invoice.warnings
        # vendor 0.15 + invoice 0.15 + date 0.15 + subtotal 0.10 + tax 0.10 + total 0.25
        assert invoice.confidence == 0.9


class TestEdgeCases:
    def test_missing_tax(self) -> None:
        text = (
            "Vendor: Lumen Copy Shop\nInvoice #: LC-9001\nDate: 2026-07-01\n"
            "Subtotal $60.00\nTotal $60.00\n"
        )
        invoice = parse_invoice(text)
        assert invoice.tax is None
        assert invoice.total == Decimal("60.00")
        assert "tax not found" in invoice.warnings
        assert invoice.confidence == 0.9

    def test_missing_tax_with_implied_difference(self) -> None:
        text = (
            "Vendor: Acme\nInvoice No: A-1\nDate: 2026-01-01\n"
            "Subtotal $100.00\nTotal $108.00\n"
        )
        invoice = parse_invoice(text)
        assert invoice.tax is None
        assert any(
            w.startswith("tax not found (implied tax") and "8.00" in w
            for w in invoice.warnings
        )

    def test_malformed_total(self) -> None:
        text = (
            "Vendor: Northwind Hardware\nInvoice No: NH-555\nDate: 2026-08-19\n"
            "Subtotal $200.00\nTax (8%) $16.00\nTotal N/A\n"
        )
        invoice = parse_invoice(text)
        assert invoice.total is None
        assert any(w.startswith("malformed total line") for w in invoice.warnings)
        assert "total not found" not in invoice.warnings
        assert invoice.confidence == 0.7

    def test_arithmetic_mismatch_keeps_reported_total(self) -> None:
        text = (
            "Vendor: Beacon Print Studio\nInvoice No: BP-310\nDate: 2026-09-02\n"
            "Subtotal $100.00\nTax (8%) $8.00\nTotal $110.00\n"
        )
        invoice = parse_invoice(text)
        assert invoice.total == Decimal("110.00")
        assert any(w.startswith("arithmetic mismatch") for w in invoice.warnings)
        assert "2.00" in next(w for w in invoice.warnings if w.startswith("arithmetic mismatch"))
        assert invoice.confidence == 0.95

    def test_conflicting_totals_keeps_first(self) -> None:
        text = (
            "Vendor: Acme\nInvoice No: A-1\nDate: 2026-01-01\n"
            "Subtotal $10.00\nTax $1.00\nTotal $11.00\nTotal $12.00\n"
        )
        invoice = parse_invoice(text)
        assert invoice.total == Decimal("11.00")
        assert any(w.startswith("conflicting total values") for w in invoice.warnings)
        assert invoice.confidence == 0.95

    def test_negative_total_flag(self) -> None:
        text = (
            "Vendor: Acme\nInvoice No: A-1\nDate: 2026-01-01\n"
            "Subtotal $60.00\nTax $0.00\nTotal -$50.00\n"
        )
        invoice = parse_invoice(text)
        assert invoice.total == Decimal("-50.00")
        assert any(w.startswith("negative total") for w in invoice.warnings)

    def test_tax_id_line_is_not_parsed_as_tax_amount(self) -> None:
        text = (
            "Vendor: Acme\nInvoice No: A-1\nDate: 2026-01-01\n"
            "Tax ID: 123456789\nSubtotal $10.00\nTax $1.00\nTotal $11.00\n"
        )
        invoice = parse_invoice(text)
        assert invoice.tax == Decimal("1.00")
        assert invoice.warnings == []

    def test_empty_text_returns_all_missing_with_warnings(self) -> None:
        invoice = parse_invoice("")
        assert invoice.vendor is None
        assert invoice.total is None
        assert invoice.raw_text == ""
        assert invoice.confidence == 0.0
        for field in ("vendor", "invoice_number", "date", "currency"):
            assert f"missing field: {field}" in invoice.warnings
        for field in ("subtotal", "tax", "total"):
            assert f"{field} not found" in invoice.warnings

    def test_vendor_fallback_from_first_non_header_line(self) -> None:
        text = (
            "INVOICE\nAcme Widgets\nInvoice #: W-1\nDate: 2026-01-01\n"
            "Subtotal $10.00\nTax $1.00\nTotal $11.00\n"
        )
        invoice = parse_invoice(text)
        assert invoice.vendor == "Acme Widgets"
        assert any("vendor inferred" in w for w in invoice.warnings)
        assert invoice.confidence == 0.95

    def test_unlabelled_iso_date_fallback(self) -> None:
        text = (
            "Vendor: Acme\nInvoice No: A-1\n2026-02-03\n"
            "Subtotal $10.00\nTax $1.00\nTotal $11.00\n"
        )
        invoice = parse_invoice(text)
        assert invoice.date == "2026-02-03"
        assert any("date inferred" in w for w in invoice.warnings)

    def test_arabic_indic_digits_in_english_layout(self) -> None:
        text = (
            "Vendor: Acme\nInvoice No: A-1\nDate: 2026-01-01\n"
            "Subtotal ١٢٣٫٤٥ USD\nTax 10.00\nTotal 133.45\n"
        )
        invoice = parse_invoice(text)
        assert invoice.subtotal == Decimal("123.45")
        assert invoice.currency == "USD"
        assert invoice.tax == Decimal("10.00")

    def test_english_currencies(self) -> None:
        for symbol, code in (("$", "USD"), ("€", "EUR"), ("£", "GBP")):
            text = (
                f"Vendor: Shop\nInvoice No: S-1\nDate: 2026-01-01\n"
                f"Subtotal {symbol}10.00\nTax {symbol}1.00\nTotal {symbol}11.00\n"
            )
            invoice = parse_invoice(text)
            assert invoice.currency == code
            assert invoice.total == Decimal("11.00")

    def test_several_currencies_earliest_used(self) -> None:
        text = (
            "Vendor: Shop\nInvoice No: S-1\nDate: 2026-01-01\n"
            "Subtotal €10.00\nTax €1.00\nTotal €11.00\n"
        )
        invoice = parse_invoice(text)
        assert invoice.currency == "EUR"


class TestDates:
    @pytest.mark.parametrize(
        ("raw", "expected", "warning_substring"),
        [
            ("2026-03-14", "2026-03-14", None),
            ("2026/03/14", "2026-03-14", None),
            ("14/04/2026", "2026-04-14", None),
            ("04/14/2026", "2026-04-14", None),
            ("14-04-2026", "2026-04-14", None),
            ("14.04.2026", "2026-04-14", None),
            ("Mar 14, 2026", "2026-03-14", None),
            ("March 14, 2026", "2026-03-14", None),
            ("14 March 2026", "2026-03-14", None),
            ("03/04/2026", "2026-04-03", "ambiguous date"),
            ("2026-02-30", None, "invalid date"),
            ("not-a-date", None, "invalid date"),
            ("1404/09/24", "1404/09/24", "Jalali"),
        ],
    )
    def test_normalize_date(
        self, raw: str, expected: str | None, warning_substring: str | None
    ) -> None:
        value, warnings = normalize_date(raw)
        assert value == expected
        if warning_substring is None:
            assert warnings == []
        else:
            assert any(warning_substring in warning for warning in warnings)

    def test_ambiguous_date_in_parser(self) -> None:
        text = (
            "Vendor: Acme\nInvoice No: A-1\nDate: 03/04/2026\n"
            "Subtotal $10.00\nTax $1.00\nTotal $11.00\n"
        )
        invoice = parse_invoice(text)
        assert invoice.date == "2026-04-03"
        assert any("ambiguous date" in w for w in invoice.warnings)
        assert invoice.confidence == 0.95

    def test_invalid_date_in_parser(self) -> None:
        text = (
            "Vendor: Acme\nInvoice No: A-1\nDate: 2026-02-30\n"
            "Subtotal $10.00\nTax $1.00\nTotal $11.00\n"
        )
        invoice = parse_invoice(text)
        assert invoice.date is None
        assert any("invalid date" in w for w in invoice.warnings)
        assert "missing field: date" in invoice.warnings


class TestSchema:
    def test_confidence_bounds(self) -> None:
        with pytest.raises(ValidationError):
            InvoiceData(confidence=1.5)
        with pytest.raises(ValidationError):
            InvoiceData(confidence=-0.1)

    def test_json_serialization_uses_floats_for_money(self) -> None:
        invoice = parse_invoice(EN_CLEAN)
        payload = invoice.model_dump(mode="json")
        assert payload["total"] == 259.2
        assert isinstance(payload["total"], float)
        assert isinstance(invoice.total, Decimal)

    def test_python_dump_keeps_decimal(self) -> None:
        invoice = parse_invoice(EN_CLEAN)
        dumped = invoice.model_dump()
        assert dumped["total"] == Decimal("259.20")
