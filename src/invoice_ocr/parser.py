"""Structured invoice / receipt field extraction.

A transparent, rule-based parser that turns normalized OCR text into a
validated :class:`InvoiceData` record with per-field warnings. Heuristics are
intentionally interpretable: every extracted field comes from an explicit
label where possible, and every fallback or inconsistency is recorded in
``warnings``.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, PlainSerializer

from .normalize import (
    detect_currency,
    extract_amounts,
    fold_arabic_variants,
    normalize_text,
)

Money = Annotated[
    Decimal,
    PlainSerializer(lambda value: float(value), return_type=float, when_used="json"),
]


class InvoiceData(BaseModel):
    """Validated structured output of the invoice extraction pipeline.

    ``confidence`` is a documented heuristic (weighted field completeness minus
    consistency penalties), **not** a calibrated probability and not Tesseract's
    word-level confidence.
    """

    vendor: str | None = None
    invoice_number: str | None = None
    date: str | None = None
    currency: str | None = None
    subtotal: Money | None = None
    tax: Money | None = None
    total: Money | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    raw_text: str = ""
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Field label patterns (applied to normalized, letter-folded lines)
# ---------------------------------------------------------------------------

_VENDOR_LABEL_RE = re.compile(
    r"(?:^|[\s|])(?:vendor|seller|merchant|billed\s+by|from|company|store|فروشنده|فروشگاه|شرکت|مغازه)"
    r"\s*[:：]\s*(.+)$",
    re.IGNORECASE,
)

_INVOICE_NO_RE = re.compile(
    r"(?:"
    r"(?:tax\s+)?invoice\s*(?:no\.?|number|num|#)"
    r"|(?:inv|receipt|bill)\.?\s*(?:no\.?|number|num|#)"
    r"|(?:invoice|receipt|bill)\s*[:：#]"
    r"|شماره\s*(?:فاکتور|رسید|صورتحساب|سفارش)"
    r"|فاکتور\s*شماره"
    r")\s*[:：#]?\s*#?\s*([A-Za-z\u0600-\u06FF0-9][A-Za-z0-9\u0600-\u06FF\-_/]*)",
    re.IGNORECASE,
)

_DATE_VALUE = (
    r"(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}"
    r"|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"
    r"|[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4}"
    r"|\d{1,2}\s+[A-Za-z]{3,9}\.?,?\s+\d{4})"
)
_DATE_LABEL_RE = re.compile(
    r"(?<![A-Za-z])(?:issue\s+date|invoice\s+date|date\s+of\s+issue|date|dated"
    r"|تاریخ(?:\s*(?:فاکتور|صدور|چاپ))?)\s*[:：]?\s*(" + _DATE_VALUE + r")",
    re.IGNORECASE,
)
_ISO_DATE_RE = re.compile(r"(?<!\d)(\d{4}[-/]\d{1,2}[-/]\d{1,2})(?!\d)")

_IGNORE_AMOUNT_LINE_RE = re.compile(
    r"\b(?:tax\s*(?:id|no\.?|number)|vat\s*(?:no\.?|number|id|reg(?:istration)?)"
    r"|invoice\s*(?:no\.?|number|#)|receipt\s*(?:no\.?|#)|date)\b"
    r"|شناسه\s*مالیاتی|شماره\s*اقتصادی|شناسه\s*ملی",
    re.IGNORECASE,
)
_SUBTOTAL_RE = re.compile(
    r"\b(?:sub[\s\-]?total|net\s+amount|net\s+total|amount\s+before\s+tax|total\s+before\s+tax)\b"
    r"|جمع\s*جزء|جمع\s*اقلام|مبلغ\s*قبل\s*از\s*مالیات|جمع\s*خالص|جمع\s*کالا",
    re.IGNORECASE,
)
_TAX_RE = re.compile(
    r"\b(?:sales\s+tax|tax|vat|gst|hst)\b|مالیات|عوارض|ارزش\s*افزوده",
    re.IGNORECASE,
)
_TOTAL_RE = re.compile(
    r"\b(?:grand\s+total|total|amount\s+due|balance\s+due|total\s+due|total\s+amount)\b"
    r"|جمع\s*کل|مبلغ\s*کل|مبلغ\s*نهایی|جمع\s*نهایی|قابل\s*پرداخت|مبلغ\s*قابل\s*پرداخت",
    re.IGNORECASE,
)

_GENERIC_HEADER_RE = re.compile(
    r"^(?:tax\s+invoice|sales\s+invoice|invoice|receipt|sales\s+receipt|bill|statement"
    r"|فاکتور(?:\s*فروش)?|فاکتور\s+رسمی|رسید(?:\s*فروش)?|صورتحساب)"
    r"(?:\s*(?:#|no\.?|number|شماره)\s*[:：]?\s*[A-Za-z0-9\u0600-\u06FF\-/]*)?\s*$",
    re.IGNORECASE,
)
_SKIP_VENDOR_LINE_RE = re.compile(
    r"^\s*(?:invoice|receipt|bill|date|due\s+date|bill\s+to|ship\s+to|sold\s+to|customer"
    r"|phone|tel|fax|email|e-mail|www\.|https?://|address|tax\s+id|vat\s+no"
    r"|po\s*(?:no\.?|number|#)|order\s*(?:no\.?|number|#)"
    r"|فاکتور|رسید|صورتحساب|تاریخ|تلفن|آدرس|ایمیل|خریدار|مشتری|کد\s*پستی|شناسه"
    r"|شماره\s*(?:فاکتور|رسید|صورتحساب|سفارش|تلفن)|جمع|مبلغ|قابل\s*پرداخت)",
    re.IGNORECASE,
)

_INVOICE_VALUE_BLACKLIST = {
    "summary",
    "date",
    "total",
    "tax",
    "subtotal",
    "number",
    "no",
    "due",
    "amount",
    "items",
    "item",
    "to",
    "from",
    "address",
    "tel",
    "phone",
    "فاکتور",
    "رسید",
    "صورتحساب",
    "تاریخ",
    "جمع",
    "مبلغ",
    "شماره",
    "صورت",
}

_MONTH_FORMATS = (
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%d %b %Y",
    "%d %B %Y",
    "%d %b, %Y",
    "%d %B, %Y",
)

_CONFIDENCE_WEIGHTS = {
    "vendor": 0.15,
    "invoice_number": 0.15,
    "date": 0.15,
    "currency": 0.10,
    "subtotal": 0.10,
    "tax": 0.10,
    "total": 0.25,
}
_PENALIZED_WARNING_PREFIXES = (
    "arithmetic mismatch",
    "conflicting",
    "ambiguous date",
    "invalid date",
    "malformed",
    "negative",
    "vendor inferred",
)
_WARNING_PENALTY = 0.05


def _fmt_money(value: Decimal) -> str:
    return f"{value:.2f}"


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def classify_amount_line(line: str) -> str | None:
    """Classify a line as ``subtotal``, ``tax``, ``total`` or ``None``.

    Expects a normalized + letter-folded line. Subtotal is checked before tax
    and total so that e.g. "Subtotal" or "Total before tax" is not misread as
    a grand total.
    """
    if _IGNORE_AMOUNT_LINE_RE.search(line):
        return None
    if _SUBTOTAL_RE.search(line):
        return "subtotal"
    if _TAX_RE.search(line):
        return "tax"
    if _TOTAL_RE.search(line):
        return "total"
    return None


def normalize_date(raw: str) -> tuple[str | None, list[str]]:
    """Normalize a date token to ISO ``YYYY-MM-DD`` when Gregorian.

    Returns ``(value, warnings)``. Numeric DD/MM/YYYY vs MM/DD/YYYY dates are
    resolved when one component exceeds 12; otherwise DD/MM/YYYY is assumed
    with a warning. Years in 1200..1600 are treated as likely Jalali (Solar
    Hijri) and kept as normalized ``YYYY/MM/DD`` strings without conversion.
    """
    value = raw.strip().rstrip(".,")
    warnings: list[str] = []
    for fmt in _MONTH_FORMATS:
        try:
            parsed = datetime.strptime(value, fmt)
            return parsed.strftime("%Y-%m-%d"), warnings
        except ValueError:
            continue

    cleaned = value.replace(".", "/").replace("-", "/")
    match = re.fullmatch(r"(\d{1,4})/(\d{1,2})/(\d{1,4})", cleaned)
    if match is None:
        return None, [f"invalid date '{value}'"]

    first, second, third = match.groups()
    if len(first) == 4:
        year, month, day = int(first), int(second), int(third)
    else:
        year = int(third)
        if len(third) == 2:
            year += 2000 if year < 50 else 1900
        a, b = int(first), int(second)
        if a > 12 and b <= 12:
            day, month = a, b
        elif b > 12 and a <= 12:
            month, day = a, b
        elif a > 12 and b > 12:
            return None, [f"invalid date '{value}'"]
        else:
            day, month = a, b
            if a != b:
                warnings.append(f"ambiguous date '{value}'; assumed DD/MM/YYYY")

    if 1200 <= year <= 1600:
        if not (1 <= month <= 12 and 1 <= day <= 31):
            return None, warnings + [f"invalid date '{value}'"]
        return (
            f"{year:04d}/{month:02d}/{day:02d}",
            warnings
            + [
                f"date '{value}' appears to be Jalali (Solar Hijri); kept as normalized "
                "string without Gregorian conversion"
            ],
        )

    try:
        return date(year, month, day).strftime("%Y-%m-%d"), warnings
    except ValueError:
        return None, warnings + [f"invalid date '{value}'"]


def _extract_vendor(lines: list[str], warnings: list[str]) -> str | None:
    for line in lines:
        folded = fold_arabic_variants(line)
        match = _VENDOR_LABEL_RE.search(folded)
        if match:
            value = line[match.start(1) : match.end(1)].strip().strip("|").strip()
            if value:
                return value

    for line in lines:
        folded = fold_arabic_variants(line)
        if _GENERIC_HEADER_RE.match(folded):
            continue
        if _SKIP_VENDOR_LINE_RE.search(folded):
            continue
        if classify_amount_line(folded) is not None:
            continue
        if len(re.findall(r"[A-Za-z\u0600-\u06FF]", line)) < 2:
            continue
        warnings.append("vendor inferred from first non-header line; verify manually")
        return line.strip()
    return None


def _extract_invoice_number(lines: list[str]) -> str | None:
    for line in lines:
        folded = fold_arabic_variants(line)
        for match in _INVOICE_NO_RE.finditer(folded):
            raw_value = line[match.start(1) : match.end(1)]
            value = raw_value.strip().strip("#:：.-_/")
            if value and value.casefold() not in _INVOICE_VALUE_BLACKLIST:
                return value
    return None


def _extract_date(lines: list[str], full_text: str) -> tuple[str | None, list[str]]:
    warnings: list[str] = []
    raw: str | None = None
    for line in lines:
        folded = fold_arabic_variants(line)
        match = _DATE_LABEL_RE.search(folded)
        if match:
            raw = line[match.start(1) : match.end(1)].strip().rstrip(".,")
            break
    if raw is None and full_text:
        match = _ISO_DATE_RE.search(full_text)
        if match:
            raw = match.group(1)
            warnings.append("date inferred from unlabelled ISO date in text; verify manually")
    if raw is None:
        return None, warnings
    normalized, date_warnings = normalize_date(raw)
    warnings.extend(date_warnings)
    return normalized, warnings


def parse_invoice(text: str) -> InvoiceData:
    """Parse normalized OCR text into a validated :class:`InvoiceData`."""
    normalized = normalize_text(text or "")
    lines = normalized.split("\n") if normalized else []

    warnings: list[str] = []
    vendor = _extract_vendor(lines, warnings)
    invoice_number = _extract_invoice_number(lines)
    date_value, date_warnings = _extract_date(lines, normalized)
    warnings.extend(date_warnings)
    currency = detect_currency(normalized) if normalized else None

    amounts: dict[str, Decimal | None] = {"subtotal": None, "tax": None, "total": None}
    malformed: dict[str, str] = {}

    for line in lines:
        folded = fold_arabic_variants(line)
        field = classify_amount_line(folded)
        if field is None:
            continue
        values = extract_amounts(line)
        if not values:
            malformed.setdefault(field, line)
            continue
        value = values[-1]
        if amounts[field] is None:
            amounts[field] = value
        elif value != amounts[field]:
            warnings.append(
                f"conflicting {field} values: {_fmt_money(amounts[field])} vs "
                f"{_fmt_money(value)}; kept {_fmt_money(amounts[field])}"
            )

    for field, line in malformed.items():
        warnings.append(f"malformed {field} line: '{line}'")

    if vendor is None:
        warnings.append("missing field: vendor")
    if invoice_number is None:
        warnings.append("missing field: invoice_number")
    if date_value is None:
        warnings.append("missing field: date")
    if currency is None:
        warnings.append("missing field: currency")

    if amounts["subtotal"] is None and "subtotal" not in malformed:
        warnings.append("subtotal not found")
    if amounts["tax"] is None and "tax" not in malformed:
        warnings.append("tax not found")
        if amounts["subtotal"] is not None and amounts["total"] is not None:
            implied_tax = amounts["total"] - amounts["subtotal"]
            if implied_tax != 0:
                warnings.append(
                    "tax not found (implied tax from subtotal and total = "
                    f"{_fmt_money(implied_tax)})"
                )
    if amounts["total"] is None and "total" not in malformed:
        warnings.append("total not found")

    if all(amounts[field] is not None for field in ("subtotal", "tax", "total")):
        subtotal = amounts["subtotal"]
        tax = amounts["tax"]
        total = amounts["total"]
        assert subtotal is not None and tax is not None and total is not None
        expected_total = subtotal + tax
        if expected_total != total:
            difference = total - expected_total
            warnings.append(
                f"arithmetic mismatch: subtotal + tax = {_fmt_money(expected_total)}, "
                f"total = {_fmt_money(total)} (difference {_fmt_money(difference)})"
            )

    for field in ("subtotal", "tax", "total"):
        value = amounts[field]
        if value is not None and value < 0:
            warnings.append(f"negative {field}: {_fmt_money(value)}")

    warnings = _dedupe(warnings)

    present = {
        "vendor": vendor is not None,
        "invoice_number": invoice_number is not None,
        "date": date_value is not None,
        "currency": currency is not None,
        "subtotal": amounts["subtotal"] is not None,
        "tax": amounts["tax"] is not None,
        "total": amounts["total"] is not None,
    }
    score = sum(weight for field, weight in _CONFIDENCE_WEIGHTS.items() if present[field])
    penalty_count = sum(
        1 for warning in warnings if warning.startswith(_PENALIZED_WARNING_PREFIXES)
    )
    confidence = round(max(0.0, min(1.0, score - _WARNING_PENALTY * penalty_count)), 3)

    return InvoiceData(
        vendor=vendor,
        invoice_number=invoice_number,
        date=date_value,
        currency=currency,
        subtotal=amounts["subtotal"],
        tax=amounts["tax"],
        total=amounts["total"],
        confidence=confidence,
        raw_text=normalized,
        warnings=warnings,
    )
