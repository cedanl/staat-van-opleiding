"""Pariteit met de goldens: de Python-uitvoer moet gelijk zijn aan de vastgelegde uitvoer (tests/golden).

Vergeleken wordt de geparste JSON: zelfde sleutels, zelfde volgorde in lijsten, teksten exact gelijk,
getallen gelijk tot 1e-6. Alleen `meta.assets` (machineafhankelijk pad) wordt genegeerd.
De demodata staat niet in deze repo: zet `SVO_DEMO` of zorg dat het standaardpad bestaat.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from svo.blokken import bouw_factsheet
from svo.cohort import kies_opleiding, lees_instelling
from svo.export import naar_json, slug

DEMO = Path(
    os.environ.get(
        "SVO_DEMO",
        r"C:\Users\Aslam\Projects\staat-van-onderwijsinstelling\data\EV299XX24_DEMO_enriched.csv",
    )
)
GOLDEN = Path(__file__).parent / "golden"
OPLEIDINGEN = [
    "B International Business Administration",
    "B Tandheelkunde",
    "M Marketing",
]
TOLERANTIE = 1e-6

pytestmark = pytest.mark.skipif(not DEMO.exists(), reason=f"demodata ontbreekt: {DEMO}")


@pytest.fixture(scope="module")
def instelling():
    return lees_instelling(DEMO)


def verschillen(a, b, pad="") -> list[str]:
    """Alle verschillen tussen verwachte (a) en gevonden (b) JSON-waarde, met pad."""
    if isinstance(a, dict) and isinstance(b, dict):
        uit = []
        for k in a.keys() - b.keys():
            uit.append(f"{pad}.{k}: ontbreekt in Python")
        for k in b.keys() - a.keys():
            uit.append(f"{pad}.{k}: extra in Python")
        for k in a.keys() & b.keys():
            uit += verschillen(a[k], b[k], f"{pad}.{k}")
        return uit
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{pad}: lengte {len(a)} (R) tegen {len(b)} (Python)"]
        uit = []
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            uit += verschillen(x, y, f"{pad}[{i}]")
        return uit
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        return [] if a is b or a == b and type(a) is type(b) else [f"{pad}: {a!r} (R) tegen {b!r}"]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return [] if abs(a - b) <= TOLERANTIE else [f"{pad}: {a!r} (R) tegen {b!r}"]
    return [] if a == b else [f"{pad}: {a!r} (R) tegen {b!r}"]


@pytest.mark.parametrize("naam", OPLEIDINGEN)
def test_pariteit_met_r(instelling, naam):
    verwacht = json.loads((GOLDEN / f"{slug(naam)}.json").read_text(encoding="utf-8"))
    D = bouw_factsheet(instelling, kies_opleiding(instelling, naam))
    gevonden = json.loads(naar_json(D))  # via de export: zo lezen het template en de test hetzelfde
    verwacht["meta"].pop("assets")
    gevonden["meta"].pop("assets")
    v = verschillen(verwacht, gevonden)
    assert not v, f"{len(v)} verschillen met R:\n" + "\n".join(v[:40])
