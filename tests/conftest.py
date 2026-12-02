"""Gedeelde fixtures: de synthetische instelling, een bachelor-datamodel en een browser (zonder netwerk)."""

from __future__ import annotations

from pathlib import Path

import pytest

from svo.blokken import bouw_factsheet
from svo.cohort import kies_opleiding, lees_instelling

FIXTURE = Path(__file__).parent / "fixtures" / "synthetisch_1cho.csv"


@pytest.fixture(scope="module")
def instelling():
    return lees_instelling(FIXTURE)


@pytest.fixture(scope="module")
def basis(instelling):
    """Datamodel van een bachelor met een instroomgroei voor opleiding en vergelijking (zelf ingevuld)."""
    D = bouw_factsheet(instelling, kies_opleiding(instelling, "B Fixture Bedrijf"))
    D["instroom"]["nieuw"]["d"], D["instroom"]["nieuw"]["d_vgl"] = 30.0, -10.0
    return D


@pytest.fixture
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    ctx = pw.sync_playwright().start()
    try:
        b = ctx.chromium.launch()
    except pw.Error:
        ctx.stop()
        pytest.skip("Chromium niet geinstalleerd")
    yield b
    b.close()
    ctx.stop()
