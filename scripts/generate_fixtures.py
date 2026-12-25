#!/usr/bin/env python3
"""Regenerate the synthetic fixture images, text files, and ground-truth JSON.

Usage: python scripts/generate_fixtures.py --out fixtures
"""

from __future__ import annotations

import sys

from invoice_ocr.fixtures import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
