"""Programmatic synthetic invoice / receipt fixtures.

These are **clean, rendered sample fixtures** generated with Pillow — not real
scanned receipts. Each fixture consists of:

- ``<id>.png``  rendered image (for preprocessing/API/Docker demos)
- ``<id>.txt``  the exact source text drawn into the image (canonical text layer)
- ``<id>.json`` ground-truth fields and expected warning substrings
- ``manifest.json`` index of all fixtures

Run ``python -m invoice_ocr.fixtures --out fixtures`` to regenerate them.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

_LATIN_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/Library/Fonts/Arial.ttf",
    "C:/Windows/Fonts/arial.ttf",
)
# Fonts with Arabic-script glyph coverage (checked locally with fontTools).
_ARABIC_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/freefont/FreeSerif.ttf",
    "/usr/share/fonts/truetype/freefont/FreeMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/opentype/unifont/unifont.otf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
)
_ARABIC_SCRIPT_RE = re.compile(r"[\u0600-\u06ff]")


DISCLAIMER = (
    "Programmatically rendered, clean synthetic sample fixtures for pipeline "
    "testing and demo evaluation — not real scanned receipts."
)


@dataclass(frozen=True)
class FixtureSpec:
    fixture_id: str
    description: str
    language: str
    text: str
    fields: dict[str, str | None]
    expected_warning_substrings: tuple[str, ...] = ()


def _clean(text: str) -> str:
    return textwrap.dedent(text).strip("\n")


FIXTURES: tuple[FixtureSpec, ...] = (
    FixtureSpec(
        fixture_id="inv_us_001",
        description="Clean English invoice in USD with explicit VAT line",
        language="en",
        text=_clean(
            """
            ACME OFFICE SUPPLY LLC
            Vendor: Acme Office Supply LLC
            Invoice No: INV-2026-0042
            Date: 2026-03-14
            ------------------------------------------------
            Item                     Qty     Price      Amount
            Ergonomic Chair            2    120.00      240.00
            ------------------------------------------------
            Subtotal                                       $240.00
            Tax (8%)                                        $19.20
            Total                                          $259.20
            """
        ),
        fields={
            "vendor": "Acme Office Supply LLC",
            "invoice_number": "INV-2026-0042",
            "date": "2026-03-14",
            "currency": "USD",
            "subtotal": "240.00",
            "tax": "19.20",
            "total": "259.20",
        },
    ),
    FixtureSpec(
        fixture_id="inv_eu_002",
        description="English/EU receipt in EUR with DD/MM/YYYY date and VAT",
        language="en",
        text=_clean(
            """
            Cafe Milano
            Vendor: Cafe Milano S.r.l.
            Receipt #: R-7781
            Date: 14/04/2026
            Espresso x2                    €6.00
            Croissant x2                   €12.50
            Subtotal                       €18.50
            VAT (20%)                       €3.70
            Total                          €22.20
            """
        ),
        fields={
            "vendor": "Cafe Milano S.r.l.",
            "invoice_number": "R-7781",
            "date": "2026-04-14",
            "currency": "EUR",
            "subtotal": "18.50",
            "tax": "3.70",
            "total": "22.20",
        },
    ),
    FixtureSpec(
        fixture_id="inv_fa_001",
        description="Persian invoice with Persian digits and thousands separators (IRR)",
        language="fa",
        text=_clean(
            """
            فروشگاه نمونه پارس
            فروشنده: فروشگاه نمونه پارس
            شماره فاکتور: ف-۱۴۰۵-۱۷
            تاریخ: ۲۰۲۶/۰۵/۱۲
            کالا                        تعداد         مبلغ
            کاغذ A4                       ۲         ۱٬۰۰۰٬۰۰۰
            خودکار                        ۵           ۲۵۰٬۰۰۰
            جمع جزء                              ۱٬۲۵۰٬۰۰۰ ریال
            مالیات بر ارزش افزوده                   ۱۲۵٬۰۰۰ ریال
            جمع کل                               ۱٬۳۷۵٬۰۰۰ ریال
            """
        ),
        fields={
            "vendor": "فروشگاه نمونه پارس",
            "invoice_number": "ف-1405-17",
            "date": "2026-05-12",
            "currency": "IRR",
            "subtotal": "1250000.00",
            "tax": "125000.00",
            "total": "1375000.00",
        },
    ),
    FixtureSpec(
        fixture_id="inv_fa_002",
        description="Persian invoice in Toman with Persian digits and a Jalali date",
        language="fa",
        text=_clean(
            """
            فروشنده: دفتر خدمات فنی آریا
            شماره فاکتور: ۰۰۴۲
            تاریخ: ۱۴۰۴/۰۹/۲۴
            خدمات مشاوره                 ۴۵۰٬۰۰۰
            جمع جزء                      ۴۵۰٬۰۰۰ تومان
            مالیات                          ۴۵٬۰۰۰ تومان
            قابل پرداخت                     ۴۹۵٬۰۰۰ تومان
            """
        ),
        fields={
            "vendor": "دفتر خدمات فنی آریا",
            "invoice_number": "0042",
            "date": "1404/09/24",
            "currency": "TOMAN",
            "subtotal": "450000.00",
            "tax": "45000.00",
            "total": "495000.00",
        },
        expected_warning_substrings=("Jalali",),
    ),
    FixtureSpec(
        fixture_id="inv_us_003",
        description="English invoice with no tax line (missing tax edge case)",
        language="en",
        text=_clean(
            """
            Lumen Copy Shop
            Vendor: Lumen Copy Shop
            Invoice #: LC-9001
            Date: 2026-07-01
            Printing services               $60.00
            Subtotal                        $60.00
            Total                           $60.00
            """
        ),
        fields={
            "vendor": "Lumen Copy Shop",
            "invoice_number": "LC-9001",
            "date": "2026-07-01",
            "currency": "USD",
            "subtotal": "60.00",
            "tax": None,
            "total": "60.00",
        },
        expected_warning_substrings=("tax not found",),
    ),
    FixtureSpec(
        fixture_id="inv_us_004",
        description="English invoice with a malformed total line (Total: N/A)",
        language="en",
        text=_clean(
            """
            Northwind Hardware
            Vendor: Northwind Hardware
            Invoice No: NH-555
            Date: 2026-08-19
            Paint and supplies              $200.00
            Subtotal                        $200.00
            Tax (8%)                         $16.00
            Total                             N/A
            """
        ),
        fields={
            "vendor": "Northwind Hardware",
            "invoice_number": "NH-555",
            "date": "2026-08-19",
            "currency": "USD",
            "subtotal": "200.00",
            "tax": "16.00",
            "total": None,
        },
        expected_warning_substrings=("malformed total",),
    ),
    FixtureSpec(
        fixture_id="inv_us_005",
        description="English invoice whose subtotal + tax does not equal total",
        language="en",
        text=_clean(
            """
            Beacon Print Studio
            Vendor: Beacon Print Studio
            Invoice No: BP-310
            Date: 2026-09-02
            Subtotal                        $100.00
            Tax (8%)                          $8.00
            Total                           $110.00
            """
        ),
        fields={
            "vendor": "Beacon Print Studio",
            "invoice_number": "BP-310",
            "date": "2026-09-02",
            "currency": "USD",
            "subtotal": "100.00",
            "tax": "8.00",
            "total": "110.00",
        },
        expected_warning_substrings=("arithmetic mismatch",),
    ),
)


def _load_font(size: int, *, arabic: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = _ARABIC_FONT_CANDIDATES if arabic else _LATIN_FONT_CANDIDATES
    for candidate in candidates:
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def _shape_for_rendering(text: str) -> str:
    """Shape Arabic-script lines for display when reshaping libs are installed.

    Pillow without libraqm (most Linux wheels) draws isolated, left-to-right
    Arabic glyphs. Optional ``arabic-reshaper`` + ``python-bidi`` packages
    produce connected right-to-left presentation forms for the rendered PNG.
    The canonical text layer used by evaluation is always the unshaped .txt.
    """
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
    except ImportError:
        return text
    rendered_lines: list[str] = []
    for line in text.splitlines():
        if _ARABIC_SCRIPT_RE.search(line):
            try:
                line = get_display(arabic_reshaper.reshape(line))
            except Exception:  # pragma: no cover - defensive against odd input
                pass
        rendered_lines.append(line)
    return "\n".join(rendered_lines)


def render_invoice_image(
    text: str,
    *,
    font_size: int = 26,
    min_width: int = 920,
    padding: int = 48,
    line_spacing: float = 1.5,
) -> Image.Image:
    """Render invoice text into a clean white-background RGB image."""
    display_text = _shape_for_rendering(text)
    has_arabic = bool(_ARABIC_SCRIPT_RE.search(text))
    font = _load_font(font_size, arabic=has_arabic)
    lines = display_text.splitlines() or [""]
    line_height = int(round(font_size * line_spacing))

    measuring = ImageDraw.Draw(Image.new("RGB", (10, 10), "white"))
    max_text_width = max(
        int(math.ceil(measuring.textlength(line, font=font))) for line in lines
    )
    width = max(min_width, max_text_width + 2 * padding)
    height = max(600, padding * 2 + len(lines) * line_height)

    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    y = padding
    for line in lines:
        draw.text((padding, y), line, fill="black", font=font)
        y += line_height
    draw.rectangle((16, 16, width - 17, height - 17), outline=(190, 190, 190), width=2)
    return image


def write_fixtures(out_dir: Path | str) -> list[Path]:
    """Write all fixture PNG/TXT/JSON files plus manifest; return written paths."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    manifest_fixtures: list[dict[str, Any]] = []

    for spec in FIXTURES:
        image_name = f"{spec.fixture_id}.png"
        text_name = f"{spec.fixture_id}.txt"
        json_name = f"{spec.fixture_id}.json"

        image = render_invoice_image(spec.text)
        image_path = out_path / image_name
        image.save(image_path, format="PNG", optimize=True)
        written.append(image_path)

        text_path = out_path / text_name
        text_path.write_text(spec.text + "\n", encoding="utf-8")
        written.append(text_path)

        spec_data = {
            "fixture_id": spec.fixture_id,
            "description": spec.description,
            "language": spec.language,
            "image": image_name,
            "text_file": text_name,
            "fields": spec.fields,
            "expected_warning_substrings": list(spec.expected_warning_substrings),
            "disclaimer": DISCLAIMER,
        }
        json_path = out_path / json_name
        json_path.write_text(
            json.dumps(spec_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        written.append(json_path)

        manifest_fixtures.append(
            {
                "fixture_id": spec.fixture_id,
                "description": spec.description,
                "language": spec.language,
                "image": image_name,
                "text_file": text_name,
                "json_file": json_name,
            }
        )

    manifest = {
        "generator": "invoice_ocr.fixtures",
        "disclaimer": DISCLAIMER,
        "fixture_count": len(FIXTURES),
        "fixtures": manifest_fixtures,
    }
    manifest_path = out_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    written.append(manifest_path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic invoice fixtures")
    parser.add_argument("--out", default="fixtures", help="Output directory")
    args = parser.parse_args(argv)
    written = write_fixtures(args.out)
    print(f"Wrote {len(written)} files ({len(FIXTURES)} fixtures) to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
