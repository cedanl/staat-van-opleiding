"""Nieuwste cohort, sparkline en samenstelling tegen de vergelijkingsgroep: zelfde privacy als de rest."""

from __future__ import annotations

import json

import pytest

from svo.blokken import bouw_factsheet
from svo.cohort import MIN_N, kies_opleiding, lees_instelling
from svo.export import naar_json
from svo.regels import MIN_N_REGEL, nieuw_export, nieuw_regel, nieuwste
from tests.synthetisch import HBO_BA, Opl, schrijf_1cho, standaard_opleidingen


def _pc(reeks: dict[int, tuple[int | None, int | None]]) -> dict:
    """pc-dict met k en n per jaar; (k, n) = (teller, noemer)."""
    return {j: {"k": k, "n": n} for j, (k, n) in reeks.items()}


def test_nieuwste_geeft_cohort_vergelijking_sparkline_en_gemiddelde_ervoor():
    o = _pc({2018: (5, 50), 2019: (6, 50), 2020: (7, 50), 2021: (8, 50), 2022: (20, 50)})
    v = _pc({2022: (10, 100)})
    w = nieuwste(o, v, "k", "n")
    assert w["jaar"] == 2022 and w["o"] == 40 and w["v"] == 10 and w["nv"] == 100
    assert w["voor"] == pytest.approx(100 * 21 / 150)  # 2019-2021
    assert [p["jaar"] for p in w["spark"]] == list(range(2017, 2023))


def test_sparkline_heeft_geen_n_en_verbergt_kleine_cohorten():
    o = _pc({2019: (1, 9), 2020: (5, 50), 2021: (5, 50), 2022: (5, 50)})
    w = nieuwste(o, _pc({2022: (5, 100)}), "k", "n")
    assert all(set(p) == {"jaar", "v"} for p in w["spark"])
    assert next(p for p in w["spark"] if p["jaar"] == 2019)["v"] is None  # n = 9
    assert next(p for p in w["spark"] if p["jaar"] == 2018)["v"] is None  # cohort ontbreekt


def test_vergelijking_onder_min_n_wordt_verborgen_in_het_model():
    o = _pc({2020: (5, 50), 2021: (5, 50), 2022: (5, 50)})
    w = nieuwste(o, _pc({2022: (2, 9)}), "k", "n")
    assert w["v"] is None  # p100: n < MIN_N
    e = nieuw_export(w)
    assert e["nv"] is None and e["v"] is None
    assert "k" not in e and "kv" not in e  # geen tellers in de export


def test_voor_is_verborgen_als_de_drie_cohorten_ervoor_samen_onder_min_n_zijn():
    o = _pc({2019: (1, 3), 2020: (1, 3), 2021: (1, 3), 2022: (5, 50)})
    assert nieuwste(o, {}, "k", "n")["voor"] is None


def test_nieuw_regel_alleen_bij_n_van_minstens_30_aan_beide_kanten():
    def w(n, nv):
        o = _pc({2020: (n // 2, n), 2021: (n // 2, n), 2022: (n // 2, n)})
        return nieuwste(o, _pc({2022: (nv // 5, nv)}), "k", "n")

    assert nieuw_regel(w(29, 500), 5, "Uitval", "De uitval", "alle") is None
    assert nieuw_regel(w(100, MIN_N_REGEL - 1), 5, "Uitval", "De uitval", "alle") is None
    r = nieuw_regel(w(100, 500), 5, "Uitval", "De uitval", "alle")
    assert r and "cohort 2022" in r["kop"] and r["ratio"] > 1


# ---- het hele model -----------------------------------------------------------------------------
@pytest.fixture(scope="module")
def inst(tmp_path_factory):
    def vo(i):  # per cohort van 60: 1 mbo (verborgen), de rest havo of vwo
        if i == 1:
            return "mbo economie niveau 4"
        return "havo profiel economie & maatschappij" if i % 2 else "vwo algemeen"

    o = Opl(**{**HBO_BA.__dict__, "naam": "B Nieuw60", "code": "99020",
               "cohorten": dict.fromkeys(range(2019, 2025), 60), "vooropleiding": vo})  # fmt: skip
    pad = schrijf_1cho(tmp_path_factory.mktemp("nw") / "n.csv", standaard_opleidingen() + [o])
    return lees_instelling(pad)


def test_samenstelling_nieuwste_cohort_toont_geen_verborgen_groep(inst):
    D = json.loads(naar_json(bouw_factsheet(inst, kies_opleiding(inst, "B Nieuw60"))))
    sam = D["instroom"]["samenstelling"]
    n = sam["n"]
    assert n == 60 and sam["label"] == "cohort 2024"
    vo = next(d for d in sam["dims"] if d["naam"] == "Vooropleiding")["groepen"]
    # 1 mbo is te klein: weg uit de groepen (onder overig), en elke getoonde groep is minstens MIN_N
    assert "mbo" not in [g["groep"] for g in vo if g["o"] is not None]
    assert all(g["o"] is None or g["o"] * n / 100 >= MIN_N - 1e-6 for g in vo)
    assert sum(g["o"] for g in vo if g["o"] is not None) == pytest.approx(100)
    assert any(g["groep"] == "overig" for g in vo)  # de verborgen groep zit in overig


def test_nieuwe_velden_hebben_geen_kleine_aantallen_en_geen_tellers(inst):
    D = json.loads(naar_json(bouw_factsheet(inst, kies_opleiding(inst, "B Nieuw60"))))
    for k in D["kerncijfers"][1:]:
        assert set(k["spark"][0]) == {"jaar", "v"}
        assert not {"k", "kv"} & set(k)
    sn = D["succes"]["status_nieuw"]
    assert sn["nv"] is None or sn["nv"] >= MIN_N
    assert all(q["n"] >= MIN_N for q in sn["delen"])
    assert all(r.get("nv") is None or r["nv"] >= MIN_N for r in D["succes"]["rend"])
    assert all(p["n"] is None or p["n"] >= MIN_N for p in D["instroom"]["nieuw"]["spark"])


def test_samenstelling_valt_terug_op_drie_cohorten_bij_een_klein_nieuwste_cohort(tmp_path):
    o = Opl(**{**HBO_BA.__dict__, "naam": "B Mini", "code": "99021",
               "cohorten": dict.fromkeys(range(2019, 2025), 20)})  # fmt: skip
    inst = lees_instelling(schrijf_1cho(tmp_path / "m.csv", standaard_opleidingen() + [o]))
    D = bouw_factsheet(inst, kies_opleiding(inst, "B Mini"))
    sam = D["instroom"]["samenstelling"]
    assert sam["label"] == "cohorten 2022–2024 samen"


def test_samenstelling_bij_terugval_noemt_n_en_kop_van_de_cohorten_samen(tmp_path):
    # nieuwste cohort 8 (< MIN_N): de som 8 + 20 + 20 = 48 zou min de twee zichtbare cohorten (tabel) de 8
    # verraden; daarom telt het kleine cohort niet mee: 2022 en 2023 samen, n = 40
    o = Opl(**{**HBO_BA.__dict__, "naam": "B Terugval", "code": "99022",
               "cohorten": {2019: 20, 2020: 20, 2021: 20, 2022: 20, 2023: 20, 2024: 8}})  # fmt: skip
    inst = lees_instelling(schrijf_1cho(tmp_path / "t.csv", standaard_opleidingen() + [o]))
    sam_d = bouw_factsheet(inst, kies_opleiding(inst, "B Terugval"))["instroom"]
    assert sam_d["samenstelling"]["label"] == "cohorten 2022–2023 samen"
    assert sam_d["samenstelling"]["n"] == 40
    assert not sam_d["samenstelling_kop"].startswith("Te weinig")
