from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from invoice_ocr.evaluate import FIELDS
from invoice_ocr.fixtures import FIXTURES, render_invoice_image, write_fixtures


class TestCommittedFixtures:
    def test_all_fixtures_exist(self, repo_fixtures_dir: Path) -> None:
        manifest = json.loads((repo_fixtures_dir / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["fixture_count"] == len(FIXTURES) == 7
        assert "not real scanned receipts" in manifest["disclaimer"]

        for spec in FIXTURES:
            assert (repo_fixtures_dir / f"{spec.fixture_id}.png").is_file()
            assert (repo_fixtures_dir / f"{spec.fixture_id}.txt").is_file()
            assert (repo_fixtures_dir / f"{spec.fixture_id}.json").is_file()

    def test_fixture_json_matches_spec(self, repo_fixtures_dir: Path) -> None:
        for spec in FIXTURES:
            data = json.loads(
                (repo_fixtures_dir / f"{spec.fixture_id}.json").read_text(encoding="utf-8")
            )
            assert data["fixture_id"] == spec.fixture_id
            assert data["fields"] == spec.fields
            assert list(data["fields"].keys()) == list(FIELDS)
            assert "not real scanned receipts" in data["disclaimer"]

    def test_fixture_images_are_readable(self, repo_fixtures_dir: Path) -> None:
        for spec in FIXTURES:
            with Image.open(repo_fixtures_dir / f"{spec.fixture_id}.png") as image:
                assert image.mode == "RGB"
                assert image.width >= 920
                assert image.height >= 600
                extrema = image.convert("L").getextrema()
                assert extrema[0] < 100  # contains dark text pixels

    def test_text_files_match_specs(self, repo_fixtures_dir: Path) -> None:
        for spec in FIXTURES:
            text = (repo_fixtures_dir / f"{spec.fixture_id}.txt").read_text(encoding="utf-8")
            assert text.strip() == spec.text.strip()


class TestFixtureGeneration:
    def test_write_fixtures_regenerates(self, tmp_path: Path) -> None:
        written = write_fixtures(tmp_path)
        assert len(written) == len(FIXTURES) * 3 + 1
        manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
        assert len(manifest["fixtures"]) == len(FIXTURES)

    def test_fixture_ids_unique(self) -> None:
        ids = [spec.fixture_id for spec in FIXTURES]
        assert len(ids) == len(set(ids))

    def test_render_invoice_image(self) -> None:
        image = render_invoice_image("Vendor: Test\nTotal: $10.00")
        assert image.mode == "RGB"
        assert image.width >= 920
        assert image.height >= 600
        dark_pixels = int((np.asarray(image.convert("L")) < 100).sum())
        assert dark_pixels > 100

    def test_render_handles_empty_text(self) -> None:
        image = render_invoice_image("")
        assert image.size[0] >= 920
