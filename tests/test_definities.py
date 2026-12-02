"""Unittests voor de definities (cohort, status, uitval, switch, rendement) op kleine handgemaakte data.

Elke student heeft een paar inschrijvingen; de tests controleren de uitkomst per definitie.
Het laatste studiejaar in de data (L) is 2022, tenzij een test iets anders zegt.
"""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from svo.cohort import (
    STATUSSEN,
    bereid_instelling,
    kies_opleiding,
    maak_cohort,
    per_cohort,
    rend,
    status_op,
    verrijk,
)
from svo.regels import onderdruk, p100, venster, verschil, wilson

HOOFD_DEFAULT = True
SCHEMA = {
    "pnr": pl.String,
    "jaar": pl.Int64,
    "code": pl.String,
    "ruwe_code": pl.String,
    "naam": pl.String,
    "vorm": pl.String,
    "fase": pl.String,
    "niveau": pl.String,
    "soort": pl.String,
    "hoofd": pl.Boolean,
    "vj_opl": pl.Int64,
    "dj": pl.Int64,
    "soort_dipl": pl.String,
    "d_uit": pl.Date,
    "inst": pl.String,
    "geslacht": pl.String,
    "leeftijd": pl.Int64,
    "int": pl.String,
    "eer": pl.String,
    "eerste_ho": pl.Int64,
    "vo_oms": pl.String,
    "eindcijfer": pl.Float64,
    "ho_voor": pl.Int64,
    "ho_voor_inst": pl.String,
    "pc4": pl.Int64,
}

BACHELOR = {"niveau": "bachelor", "soort": "wetenschappelijk onderwijs", "fase": "bachelor"}
MASTER = {"niveau": "master", "soort": "wetenschappelijk onderwijs", "fase": "master"}
DIPL_BA = "Hoofd-bachelor-diploma binnen de instelling"
DIPL_MA = "Hoofd-master-diploma binnen de instelling"


def ins(pnr, jaar, code, vj=None, **kw):
    """Een inschrijving. `vj` is het verblijfsjaar in de opleiding (standaard: eerstejaars)."""
    basis = {
        "pnr": pnr,
        "jaar": jaar,
        "code": code,
        "ruwe_code": code,
        "naam": f"B Opleiding {code}",
        "vorm": "voltijd",
        "hoofd": True,
        "vj_opl": 1 if vj is None else vj,
        "dj": None,
        "soort_dipl": None,
        "d_uit": None,
        "inst": "99XX",
        "geslacht": "vrouw",
        "leeftijd": 19,
        "int": "geen internationale student",
        "eer": None,
        "eerste_ho": jaar,
        "vo_oms": "vwo profiel natuur & techniek",
        "eindcijfer": 7.0,
        "ho_voor": None,
        "ho_voor_inst": None,
        "pc4": 1011,
        **BACHELOR,
    }
    basis.update(kw)
    return basis


def maak_inst(rijen, L=2022):
    """Bouw een Instelling uit handgemaakte inschrijvingen; een rij met jaar L zorgt voor de peildatum."""
    rijen = list(rijen)
    if not any(r["jaar"] == L for r in rijen):
        rijen.append(ins("anker", L, "99999", vj=5))
    r = pl.DataFrame(rijen, schema=SCHEMA).with_row_index("_rij")
    return bereid_instelling(r, sl={})


def uitkomst(inst, code="A", horizon=2, k=1):
    """Status na k jaar per student van het cohort van opleiding `code`."""
    c0 = inst.coh_alle.filter(pl.col("code") == code)
    s = status_op(inst, c0, k)
    return {r["pnr"]: (r["status"], r["waarneembaar"]) for r in s.iter_rows(named=True)}


def test_cohort_is_eerstejaars_opleiding_en_schakelprogramma_telt_niet():
    inst = maak_inst(
        [
            ins("s1", 2018, "A"),
            ins("s1", 2019, "A", vj=2),  # tweede jaar: geen cohort
            ins("s2", 2018, "A", fase="schakelprogramma"),  # schakelprogramma: telt niet
            ins("s3", 2018, "A", hoofd=False),  # geen hoofdinschrijving
            ins("s4", 2018, "A", vorm="deeltijd"),  # andere vorm blijft in het cohort van de code
        ]
    )
    coh = inst.coh_alle.filter(pl.col("code") == "A")
    assert sorted(coh["pnr"].to_list()) == ["s1", "s4"]
    # maak_cohort los: schakelprogramma valt eruit, een student telt een keer per opleiding
    ruw = pl.DataFrame(
        [
            ins("x", 2018, "A"),
            ins("x", 2019, "A", vj=1),
        ],  # twee keer verblijfsjaar 1 (bijv. herstart)
        schema=SCHEMA,
    )
    een = maak_cohort(ruw)
    assert een.height == 1
    assert een["jaar"].to_list() == [2018]  # de vroegste inschrijving


def test_uitval_vaste_horizon():
    inst = maak_inst(
        [
            ins("blijft", 2018, "A"),
            ins("blijft", 2019, "A", vj=2),
            ins("valt_uit", 2018, "A"),
            ins("nog_niet_te_zien", 2022, "A"),  # jaar + 1 > L: niet waarneembaar
        ]
    )
    uit = uitkomst(inst)
    assert uit["blijft"] == ("Nog bezig", True)
    assert uit["valt_uit"] == ("Uitval", True)
    assert uit["nog_niet_te_zien"][1] is False  # niet waarneembaar: telt niet mee in n
    # per cohort: alleen waarneembare studenten tellen in de noemer
    verrijkt = verrijk(inst, inst.coh_alle.filter(pl.col("code") == "A"), horizon=2)
    pc = per_cohort(verrijkt, [2018, 2022], 2022, [3, 4, 5], True, 4)
    assert (pc[2018]["n_u"], pc[2018]["k_u"]) == (2, 1)
    assert pc[2022]["n"] == 1 and pc[2022]["n_u"] is None


def test_terugkeerder_telt_na_een_jaar_als_uitval_maar_op_de_horizon_als_nog_bezig():
    inst = maak_inst(
        [
            ins("terug", 2018, "A"),
            ins("terug", 2020, "A", vj=2),  # 2019 niet ingeschreven, 2020 weer
        ]
    )
    assert uitkomst(inst, k=1)["terug"][0] == "Uitval"  # vaste horizon na 1 jaar
    assert uitkomst(inst, k=2)["terug"][0] == "Nog bezig"  # op nominaal + 1 weer ingeschreven


def test_diploma_elders_zelfde_niveau_en_ander_niveau():
    inst = maak_inst(
        [
            ins("elders", 2018, "A"),
            # bachelordiploma in een andere opleiding, in het eerste jaar behaald (dj <= jaar + k - 1)
            ins("elders", 2018, "B", vj=3, dj=2018, soort_dipl=DIPL_BA),
            ins("anderniveau", 2018, "A"),
            ins("anderniveau", 2018, "M", vj=1, dj=2018, soort_dipl=DIPL_MA, **MASTER),
            ins("eigen", 2018, "A", dj=2018, soort_dipl=DIPL_BA),
        ]
    )
    uit = uitkomst(inst, k=1)
    assert uit["elders"][0] == "Diploma elders (zelfde niveau)"
    assert (
        uit["anderniveau"][0] == "Ander niveau"
    )  # een masterdiploma is geen bachelordiploma elders
    assert uit["eigen"][0] == "Diploma eigen opleiding"


def test_diploma_telt_pas_vanaf_het_jaar_dat_het_behaald_is():
    inst = maak_inst(
        [
            ins("laat", 2018, "A"),
            ins("laat", 2019, "A", vj=2),
            ins("laat", 2019, "A", vj=2, dj=2019, soort_dipl=DIPL_BA),  # diploma in 2019
        ]
    )
    assert uitkomst(inst, k=1)["laat"][0] == "Nog bezig"  # diploma van 2019 telt nog niet bij k = 1
    assert uitkomst(inst, k=2)["laat"][0] == "Diploma eigen opleiding"


AD = {"niveau": "associate degree", "soort": "hoger beroepsonderwijs", "fase": "associate degree"}
DIPL_AD = "Hoofd-associate degree-diploma binnen de actuele instelling"


def test_eerder_diploma_telt_niet_als_uitkomst_van_het_volgende_cohort():
    """Ad-diploma voor de hbo-bachelor, bachelordiploma voor de master: geen uitkomst van het nieuwe cohort.

    Zonder deze regel stond een Ad-gediplomeerde in de bachelor na 1 jaar op "Diploma elders" en telde
    het Ad-diploma mee in het bachelorrendement; een gestopte master met een eigen bachelordiploma stond
    op "Ander niveau" in plaats van gestopt.
    """
    hbo = {"soort": "hoger beroepsonderwijs"}
    inst = maak_inst(
        [
            ins("ad", 2017, "AD", naam="Ad X", **AD),
            ins("ad", 2018, "AD", vj=2, naam="Ad X", dj=2018, soort_dipl=DIPL_AD, **AD),
            ins("ad", 2019, "B", naam="B Y", **{**BACHELOR, **hbo}),
            ins("ad", 2020, "B", vj=2, naam="B Y", **{**BACHELOR, **hbo}),
            ins("ba", 2015, "A", dj=2017, soort_dipl=DIPL_BA),
            ins("ba", 2018, "M", **MASTER),  # gestopt na een jaar master
        ]
    )
    assert uitkomst(inst, "B", k=1)["ad"][0] == "Nog bezig"
    assert uitkomst(inst, "M", k=2)["ba"][0] == "Uitval"
    b = verrijk(inst, inst.coh_alle.filter(pl.col("code") == "B"), horizon=2)
    assert b["dj_zelfde"].to_list() == [None]  # het Ad-diploma telt niet in het bachelorrendement


def test_bachelor_naar_master_is_doorstroom_en_geen_switch():
    inst = maak_inst(
        [
            ins("doorstroom", 2018, "A", dj=2018, soort_dipl=DIPL_BA),
            ins("doorstroom", 2019, "M", vj=1, **MASTER),
            ins("switcht", 2018, "A"),
            ins("switcht", 2019, "B", vj=1),  # andere bachelor: zelfde niveau
            ins("naar_master_zonder_diploma", 2018, "A"),
            ins("naar_master_zonder_diploma", 2019, "M", vj=1, **MASTER),
        ]
    )
    uit = uitkomst(inst, k=1)
    assert uit["switcht"][0] == "Switch"
    # naar een master zonder bachelordiploma: ander niveau, nooit switch
    assert uit["naar_master_zonder_diploma"][0] == "Ander niveau"
    assert uit["doorstroom"][0] == "Diploma eigen opleiding"
    verrijkt = verrijk(inst, inst.coh_alle.filter(pl.col("code") == "A"), horizon=2)
    sw = {r["pnr"]: r["switch1"] for r in verrijkt.iter_rows(named=True)}
    assert sw == {"doorstroom": False, "switcht": True, "naar_master_zonder_diploma": False}


def test_rendement_binnen_k_jaar_en_waarneembaarheid():
    inst = maak_inst(
        [
            ins("snel", 2017, "A", dj=2019, soort_dipl=DIPL_BA),  # diploma in jaar 3
            ins("traag", 2017, "A", dj=2021, soort_dipl=DIPL_BA),  # diploma in jaar 5
            ins("geen", 2017, "A"),
            ins("recent", 2021, "A"),  # 2021 + 3 > 2022: nog niet waarneembaar voor k = 3
        ]
    )
    v = verrijk(inst, inst.coh_alle.filter(pl.col("code") == "A"), horizon=4)
    r3 = rend(v, 3, inst.L)
    assert sorted(r3["pnr"].to_list()) == ["geen", "snel", "traag"]  # 'recent' valt weg
    assert dict(zip(r3["pnr"], r3["ok"], strict=True)) == {
        "snel": True,
        "traag": False,
        "geen": False,
    }
    r5 = rend(v, 5, inst.L)
    assert r5.height == 3 and r5.filter(pl.col("ok")).height == 2  # 2017 + 5 = 2022: waarneembaar


def test_opleiding_kiezen_zonder_duo_tabel_gebruikt_standaard_nominale_duur():
    inst = maak_inst([ins("s", 2018, "A")])
    opl = kies_opleiding(inst, "B Opleiding A")
    assert (opl.type, opl.nom, opl.horizon, opl.slx) == ("wo_ba", 3, 4, None)
    assert opl.rend_k == [3, 4, 5] and opl.rend_kpi == 4
    assert "aangenomen 3 jaar" in opl.nom_noot


def test_statussen_volgorde_is_vast():
    assert STATUSSEN[0] == "Diploma eigen opleiding" and STATUSSEN[-1] == "Uitval"


# ---- statistiek en privacy ---------------------------------------------------------------------------
def test_wilson_interval():
    lo, hi = wilson(5, 10)  # bekende waarde: 23,7% tot 76,3%
    assert lo == pytest.approx(23.659, abs=1e-3) and hi == pytest.approx(76.341, abs=1e-3)
    lo0, hi0 = wilson(0, 20)  # ook bij 0 successen een ondergrens van 0 en een bovengrens > 0
    assert lo0 == pytest.approx(0, abs=1e-9) and 0 < hi0 < 20
    assert wilson(1, 0) == (None, None)
    assert wilson(3, None) == (None, None)


def test_verschil_van_proporties():
    v = verschil(50, 100, 30, 100)
    assert v["d"] == pytest.approx(20)
    assert v["zeker"] is True and v["lo"] > 0
    assert verschil(5, 10, 5, 10)["zeker"] is False
    assert verschil(1, 0, 1, 10) == {"d": None, "lo": None, "hi": None, "zeker": False}


def test_p100_en_venster_negeren_kleine_groepen():
    assert p100(5, 9) is None  # onder MIN_N
    assert p100(5, 10) == 50
    pc_o = {j: {"jaar": j, "n_u": 20, "k_u": 4} for j in (2019, 2020, 2021)}
    pc_o[2022] = {"jaar": 2022, "n_u": 5, "k_u": 1}  # te klein: laatste waarneembare cohort is 2021
    pc_v = {j: {"jaar": j, "n_u": 100, "k_u": 40} for j in (2019, 2020, 2021, 2022)}
    w = venster(pc_o, pc_v, "k_u", "n_u")
    assert (w["jaar"], w["van"], w["tot"]) == (2021, 2019, 2021)
    assert (w["o"], w["o3"], w["n3"], w["v3"]) == (20, 20, 60, 40)


def test_onderdruk_voegt_kleine_cellen_samen_zonder_complement():
    # een kleine cel (4) gaat naar overig; overig < 10, dus ook de kleinste getoonde cel erbij
    assert onderdruk([("a", 50), ("b", 12), ("c", 4)]) == [("a", 50), ("overig", 16)]
    # alles groot genoeg: ongewijzigd
    assert onderdruk([("a", 50), ("b", 12)]) == [("a", 50), ("b", 12)]
    # alleen "overig" over: niets te tonen
    assert onderdruk([("a", 3), ("b", 4)]) == []


def test_uitschrijfdatum_blijft_een_datum():
    """d_uit is een datum; een lege uitschrijving blijft None (geen crash in verrijk)."""
    inst = maak_inst([ins("s", 2018, "A", d_uit=dt.date(2019, 1, 15))])
    v = verrijk(inst, inst.coh_alle.filter(pl.col("code") == "A"), horizon=2)
    assert v["d_uit"].to_list() == [dt.date(2019, 1, 15)]


def test_verrijk_telt_student_met_twee_eerstejaarsinschrijvingen_in_een_jaar_niet_dubbel():
    """Een student met twee opleidingen in hetzelfde jaar is twee cohortrijen (per code), geen vier."""
    inst = maak_inst(
        [
            ins("s1", 2018, "A"),
            ins("s1", 2018, "B"),
            ins("s1", 2019, "A", vj=2),
            ins("s2", 2018, "A"),
            ins("s2", 2019, "A", vj=2),
        ]
    )
    c0 = inst.coh_alle.filter(pl.col("code").is_in(["A", "B"]))
    assert c0.height == 3
    v = verrijk(inst, c0, horizon=2)
    assert v.height == c0.height
    assert v.select("pnr", "code").is_unique().all()


def test_hbo_bachelor_toont_studieduur_in_plaats_van_doorstroom(instelling):
    # een hogeschool heeft weinig masters; de stap naar een wo-master ligt buiten de instelling (en haar 1CHO)
    from svo.blokken import bouw_factsheet
    from svo.cohort import kies_opleiding

    D = bouw_factsheet(instelling, kies_opleiding(instelling, "B Fixture Bedrijf"))
    assert D["meta"]["type"] == "hbo_ba"
    assert D["succes"]["door"] is None
    assert "Doorstroom" not in [x["t"] for x in D["definities"]]
    assert D["succes"]["duur_kop"]  # de studieduur staat er (of de reden dat hij te klein is)
