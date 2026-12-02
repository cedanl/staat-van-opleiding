"""De export (JSON en window.D) bevat geen aantallen onder MIN_N op plekken die het template verbergt."""

from __future__ import annotations

import json

import pytest

from svo.blokken import bouw_factsheet
from svo.cohort import MIN_N, kies_opleiding, lees_instelling
from svo.export import naar_json
from tests.synthetisch import AD, HBO_BA, WO_MA, Opl, schrijf_1cho, standaard_opleidingen

N_SLEUTELS = {"n", "n3", "nv", "nv3", "na", "nb", "n_uitv"}
# bewust zichtbaar in het template: cohortgrootte (instroom, staafjes) en totalen in noten
TOEGESTAAN = ("kerncijfers[0].spark", "kerncijfers[0].waarde")


def kleine_n(x, pad=""):
    """Alle plekken met een aantal tussen 0 en MIN_N (exclusief)."""
    uit = []
    if isinstance(x, dict):
        for k, v in x.items():
            p = f"{pad}.{k}" if pad else k
            if k in N_SLEUTELS and isinstance(v, int) and not isinstance(v, bool) and v < MIN_N:
                uit.append((p, v))
            uit += kleine_n(v, p)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            uit += kleine_n(v, f"{pad}[{i}]")
    return [t for t in uit if not t[0].startswith(TOEGESTAAN)]


@pytest.fixture(scope="module")
def inst(tmp_path_factory):
    def vo(i):  # een kleine groep mbo
        return "mbo economie niveau 4" if i == 1 else "vwo algemeen"

    jaren = range(2019, 2025)
    extra = [
        Opl(**{**HBO_BA.__dict__, "naam": "B Klein", "code": "99007", "cohorten": dict.fromkeys(jaren, 6)}),
        Opl(**{**WO_MA.__dict__, "naam": "M Klein", "code": "99008", "cohorten": dict.fromkeys(jaren, 6)}),
        Opl(**{**AD.__dict__, "naam": "Ad Mix", "code": "99009", "vooropleiding": vo,
               "cohorten": {**dict.fromkeys(range(2019, 2023), 6), **dict.fromkeys(range(2023, 2025), 40)}}),
    ]  # fmt: skip
    pad = schrijf_1cho(tmp_path_factory.mktemp("exp") / "e.csv", standaard_opleidingen() + extra)
    return lees_instelling(pad)


@pytest.mark.parametrize("naam", ["B Klein", "M Klein", "Ad Mix", "B Fixture Bedrijf"])
def test_export_bevat_geen_kleine_aantallen(inst, naam):
    D = json.loads(naar_json(bouw_factsheet(inst, kies_opleiding(inst, naam))))
    assert kleine_n(D) == []


def test_verborgen_tegels_en_staven_hebben_geen_aandeel(inst):
    D = json.loads(naar_json(bouw_factsheet(inst, kies_opleiding(inst, "B Klein"))))
    assert all(
        t["aandeel"] is None and t["n"] is None
        for t in D["instroom"]["tegels"]
        if not t["zichtbaar"]
    )
    assert all(q["n"] >= MIN_N for q in D["succes"]["duur"])  # studieduur: kleine jaren samengevoegd
    # het vergelijkingsaantal wordt "n < 10" in plaats van een los getal (zie het template)
    for k in D["kerncijfers"]:
        if k["id"] != "instroom" and not k.get("leeg"):
            assert k["nv3"] is None or k["nv3"] >= MIN_N


def test_stand_na_1_jaar_in_de_export_heeft_geen_kleine_n(inst):
    D = json.loads(naar_json(bouw_factsheet(inst, kies_opleiding(inst, "Ad Mix"))))
    e = D["eerste"]
    assert e["n"] is None or e["n"] >= MIN_N
    assert all(q["n"] >= MIN_N for q in e["delen"] + e["vdelen"])
