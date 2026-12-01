"""Preview: PNG per pagina van een PDF."""

from __future__ import annotations

from pathlib import Path

from svo.preview import maak_preview

VOORBEELD = Path(__file__).parents[1] / "voorbeelden" / "factsheet_m-marketing.pdf"


def test_preview_maakt_png_per_pagina(tmp_path):
    paden = maak_preview(VOORBEELD, tmp_path, dpi=30)
    assert len(paden) >= 1
    assert all(p.read_bytes().startswith(b"\x89PNG") for p in paden)
    assert paden[0].name == "m-marketing_p01.png"
