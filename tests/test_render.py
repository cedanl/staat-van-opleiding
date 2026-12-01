"""Renderen: alle assets die het template laadt staan in het pakket; een PDF komt uit de browser."""

from __future__ import annotations

import re
import time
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


def _renderer(timeout_ms):
    pytest.importorskip("playwright")
    r = render.Renderer(timeout_ms=timeout_ms)
    try:
        r.__enter__()
    except render.RenderFout as e:
        if "Chromium" in str(e):
            pytest.skip("Chromium niet geinstalleerd")
        raise
    return r


def test_tekenfout_in_het_template_wordt_direct_een_renderfout(tmp_path):
    r = _renderer(60_000)  # ruim: de fout moet er direct uit komen, niet na de timeout
    try:
        t0 = time.perf_counter()
        with pytest.raises(render.RenderFout, match="Fout bij het tekenen"):
            r.pdf({}, tmp_path / "x.pdf")
        assert time.perf_counter() - t0 < 20
    finally:
        r.__exit__(None, None, None)


def test_timeout_bij_laden_wordt_een_renderfout(tmp_path):
    r = _renderer(1)  # 1 ms: goto loopt altijd op een Playwright-TimeoutError
    try:
        with pytest.raises(render.RenderFout, match="niet klaar"):
            r.pdf({}, tmp_path / "x.pdf")
    finally:
        r.__exit__(None, None, None)
