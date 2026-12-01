"""Randgevallen: opleidingen zonder waarneembaar cohort van minstens MIN_N studenten."""

from __future__ import annotations

import pytest

from svo.blokken import bouw_factsheet
from svo.cohort import MIN_N, kies_opleiding, lees_instelling
from tests.synthetisch import AD, HBO_BA, WO_MA, Opl, schrijf_1cho, standaard_opleidingen

JAREN = range(2019, 2025)


def _instelling(tmp_path):
    extra = [
        # nieuwe opleiding: alleen het laatste cohort, dus nog niets waarneembaars
        Opl(**{**HBO_BA.__dict__, "naam": "B Nieuw", "code": "99004", "cohorten": {2024: 25}}),
        Opl(**{**WO_MA.__dict__, "naam": "M Nieuw", "code": "99005", "cohorten": {2024: 25}}),
        # kleine opleiding: elk cohort onder MIN_N
        Opl(
            **{
                **AD.__dict__,
                "naam": "Ad Klein",
                "code": "99006",
                "cohorten": dict.fromkeys(JAREN, 6),
            }
        ),
        Opl(
            **{
                **HBO_BA.__dict__,
                "naam": "B Klein",
                "code": "99007",
                "cohorten": dict.fromkeys(JAREN, 6),
            }
        ),
        Opl(
            **{
                **WO_MA.__dict__,
                "naam": "M Klein",
                "code": "99008",
                "cohorten": dict.fromkeys(JAREN, 6),
            }
        ),
    ]
    pad = schrijf_1cho(tmp_path / "klein_1cho.csv", standaard_opleidingen() + extra)
    return lees_instelling(pad)


@pytest.fixture(scope="module")
def inst(tmp_path_factory):
    return _instelling(tmp_path_factory.mktemp("klein"))


@pytest.mark.parametrize("naam", ["B Nieuw", "M Nieuw", "Ad Klein", "B Klein", "M Klein"])
def test_opleiding_zonder_waarneembaar_cohort_geeft_een_factsheet(inst, naam):
    D = bouw_factsheet(inst, kies_opleiding(inst, naam))
    leeg = [k for k in D["kerncijfers"] if k["id"] != "instroom"]
    assert leeg and all(k.get("leeg") for k in leeg)
    assert all(k["sub"] == "nog niet waarneembaar" for k in leeg)
    assert D["groepen"]["kop"] == "Te weinig studenten om groepen te vergelijken"
    assert all(q["toon"] is False for g in D["groepen"]["groepen"] for q in g["groepen"])
    if not D["meta"]["master"]:
        assert D["eerste"]["route"] == [] or all(not r["toon"] for r in D["eerste"]["route"])
        assert "nog niet waarneembaar" in D["eerste"]["kop"]


def test_kies_opleiding_zonder_cohort_in_de_vorm_geeft_duidelijke_fout(inst):
    with pytest.raises(ValueError, match="deeltijd"):
        kies_opleiding(inst, "B Fixture Bedrijf", "deeltijd")
    assert MIN_N == 10
