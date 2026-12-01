"""Renderen: alle assets die het template laadt staan in het pakket; een PDF komt uit de browser."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from svo import blokken, render

ASSETS = Path(blokken.__file__).parent / "assets"


def test_template_assets_staan_in_het_pakket():
    html = render.TEMPLATE.read_text(encoding="utf-8")
    bestanden = {"web/npuls.css", "logos/npuls-logo-horizontaal-zwart.png", "vormen/cc-by-sa.svg"}
    bestanden |= {f"illustraties/{n}.svg" for n in re.findall(r'illu:"([a-z-]+)"', html)}
    assert len(bestanden) >= 8
    for b in bestanden:
        assert (ASSETS / b).is_file(), b


def test_assets_url_en_override(monkeypatch):
    monkeypatch.delenv("NPULS_ASSETS_DIR", raising=False)
    assert blokken.standaard_assets().startswith("file:///") and blokken.standaard_assets().endswith(
        "/assets/"
    )
    monkeypatch.setenv("NPULS_ASSETS_DIR", str(ASSETS))
    assert blokken.standaard_assets().endswith("/assets/")


def test_pdf_van_een_minimaal_datamodel_geeft_duidelijke_fout(tmp_path):
    pytest.importorskip("playwright")
    try:
        with render.Renderer(timeout_ms=3000) as r, pytest.raises(render.RenderFout, match="klaar"):
            r.pdf({}, tmp_path / "x.pdf")
    except render.RenderFout as e:
        if "Chromium" in str(e):
            pytest.skip("Chromium niet geinstalleerd")
        raise
