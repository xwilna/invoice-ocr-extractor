from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from invoice_ocr.fixtures import write_fixtures  # noqa: E402


@pytest.fixture(scope="session")
def repo_fixtures_dir() -> Path:
    """The committed fixtures directory at the repository root."""
    path = ROOT / "fixtures"
    assert path.is_dir(), "fixtures/ directory is missing from the repository"
    return path


@pytest.fixture(scope="session")
def generated_fixtures_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Freshly generated fixtures in a temporary directory."""
    out = tmp_path_factory.mktemp("fixtures")
    write_fixtures(out)
    return out
