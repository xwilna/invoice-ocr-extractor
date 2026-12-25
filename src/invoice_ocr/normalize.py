"""Text normalization helpers for English and Persian/Arabic invoice text.

Covers:
- Persian (U+06F0..U+06F9) and Arabic-Indic (U+0660..U+0669) digit conversion
- Persian/Arabic decimal and thousands separators (٫ / ٬)
- Bidi marks, ZWNJ, whitespace and line-ending cleanup
- Currency symbol and alias detection / normalization
- Robust amount parsing (US, European and Persian number formats)
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
ARABIC_INDIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"

_DIGIT_TRANSLATION = str.maketrans(
    PERSIAN_DIGITS + ARABIC_INDIC_DIGITS,
    "0123456789" + "0123456789",
)
_SEPARATOR_TRANSLATION = str.maketrans(
    {
        "\u066b": ".",  # Arabic decimal separator ٫
        "\u066c": ",",  # Arabic thousands separator ٬
        "\u066a": "%",  # Arabic percent sign ٪
    }
)
_LETTER_TRANSLATION = str.maketrans(
    {
        "\u064a": "\u06cc",  # ي -> ی
        "\u0649": "\u06cc",  # ى -> ی
        "\u0643": "\u06a9",  # ك -> ک
        "\u0629": "\u0647",  # ة -> ه
    }
)

_BIDI_MARKS_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_ZWNJ_RE = re.compile(r"[\u200c\u200d]")
_MULTI_SPACE_RE = re.compile(r"[ \t\u00a0]+")

CURRENCY_SYMBOLS = "$€£﷼¥₹"

# Canonical currency codes and the aliases that map to them.
_CURRENCY_RULES: tuple[tuple[str, str], ...] = (
    ("USD", r"\bUSD\b|US\$|\$|\bdollars?\b"),
    ("EUR", r"\bEUR\b|€|\beuros?\b"),
    ("GBP", r"\bGBP\b|£|\bpounds?\b"),
    ("TOMAN", r"\bIRT\b|\bTOMANS?\b|تومان|تومن"),
    ("IRR", r"\bIRR\b|\bRIALS?\b|ریال"),
)
_COMPILED_CURRENCY_RULES = tuple(
    (code, re.compile(pattern, re.IGNORECASE)) for code, pattern in _CURRENCY_RULES
)

_CURRENCY_WORD_RE = re.compile(
    r"\b(?:USD|EUR|GBP|IRR|IRT|TOMANS?|DOLLARS?|EUROS?|POUNDS?|RIALS?)\b|تومان|تومن|ریال",
    re.IGNORECASE,
)
_CURRENCY_SIGN_BEFORE_MINUS_RE = re.compile(r"[$€£﷼]\s*([-+])\s*(?=\d)")
_SIGN_BEFORE_CURRENCY_RE = re.compile(r"([-+])\s*[$€£﷼]\s*(?=\d)")
_CURRENCY_BEFORE_NUMBER_RE = re.compile(r"[$€£﷼]\s*(?=\d)")
_NUMBER_TOKEN_RE = re.compile(r"(?<![\w])[-+]?\d[\d,]*(?:\.\d+)?(?![\w%])(?!\s*%)")


def normalize_digits(text: str) -> str:
    """Convert Persian and Arabic-Indic digits to ASCII digits."""
    if not text:
        return ""
    return text.translate(_DIGIT_TRANSLATION)


def fold_arabic_variants(text: str) -> str:
    """Fold common Arabic letter variants to their Persian equivalents.

    This is a 1:1 character translation (same length), so match offsets on the
    folded text can be used to slice the original text.
    """
    if not text:
        return ""
    return text.translate(_LETTER_TRANSLATION)


def normalize_text(text: str) -> str:
    """Normalize raw OCR / pasted text for downstream parsing.

    Steps: unify line endings, convert digits to ASCII, convert Persian/Arabic
    separators, strip bidi control marks, replace ZWNJ with spaces, collapse
    horizontal whitespace, strip each line and drop empty lines.
    """
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.translate(_DIGIT_TRANSLATION)
    text = text.translate(_SEPARATOR_TRANSLATION)
    text = _BIDI_MARKS_RE.sub("", text)
    text = _ZWNJ_RE.sub(" ", text)
    lines: list[str] = []
    for raw_line in text.split("\n"):
        line = _MULTI_SPACE_RE.sub(" ", raw_line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def detect_currency(text: str) -> str | None:
    """Return the first canonical currency code mentioned in ``text``.

    Canonical codes: ``USD``, ``EUR``, ``GBP``, ``TOMAN``, ``IRR``.
    """
    if not text:
        return None
    best: tuple[int, int, str] | None = None
    for priority, (code, pattern) in enumerate(_COMPILED_CURRENCY_RULES):
        match = pattern.search(text)
        if match is None:
            continue
        candidate = (match.start(), priority, code)
        if best is None or candidate < best:
            best = candidate
    return None if best is None else best[2]


# Backwards/alternate name used in the brief.
normalize_currency = detect_currency


def parse_amount(token: str) -> Decimal | None:
    """Parse a single amount token into a :class:`Decimal`.

    Supports currency prefixes/suffixes, thousands separators with ``,``,
    ``.`` or spaces, Persian/Arabic digits and separators, and accounting
    negatives such as ``(12.50)``.

    Returns ``None`` when the token is not a valid number.
    """
    if token is None:
        return None
    s = str(token).strip()
    if not s:
        return None
    s = s.translate(_DIGIT_TRANSLATION).translate(_SEPARATOR_TRANSLATION)
    s = s.replace("\u00a0", " ")
    s = _CURRENCY_WORD_RE.sub("", s)
    for symbol in CURRENCY_SYMBOLS:
        s = s.replace(symbol, "")
    s = s.replace(" ", "").replace("\t", "")
    if not s:
        return None

    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1]
    if s.startswith("-"):
        negative = True
        s = s[1:]
    elif s.startswith("+"):
        s = s[1:]
    if s.endswith("-"):
        negative = True
        s = s[:-1]
    elif s.endswith("+"):
        s = s[:-1]

    s = s.rstrip(".,")
    if not s or not re.fullmatch(r"\d[\d,.]*", s):
        return None

    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            # European style: 1.234,56
            s = s.replace(".", "").replace(",", ".")
        else:
            # US/UK style: 1,234.56
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        if len(parts) > 2:
            s = "".join(parts)
        else:
            left, right = parts
            if len(right) == 3 and 1 <= len(left) <= 3:
                s = left + right
            else:
                s = left + "." + right
    elif "." in s:
        parts = s.split(".")
        if len(parts) > 2:
            s = "".join(parts)
        else:
            left, right = parts
            if len(right) == 3 and 1 <= len(left) <= 3 and left != "0":
                s = left + right
            else:
                s = left + "." + right

    try:
        value = Decimal(s)
    except InvalidOperation:
        return None
    return -value if negative else value


def extract_amounts(line: str) -> list[Decimal]:
    """Extract all parseable amount tokens from a single line, in order.

    Numbers immediately followed by a percent sign are ignored so that lines
    like ``Tax (8%) $9.60`` yield only ``9.60``.
    """
    if not line:
        return []
    prepared = line.translate(_DIGIT_TRANSLATION).translate(_SEPARATOR_TRANSLATION)
    prepared = _CURRENCY_SIGN_BEFORE_MINUS_RE.sub(r"\1", prepared)
    prepared = _SIGN_BEFORE_CURRENCY_RE.sub(r"\1", prepared)
    prepared = _CURRENCY_BEFORE_NUMBER_RE.sub("", prepared)
    results: list[Decimal] = []
    for match in _NUMBER_TOKEN_RE.finditer(prepared):
        value = parse_amount(match.group(0))
        if value is not None:
            results.append(value)
    return results
