"""Privacy: geen enkele verborgen waarde mag uit totalen en zichtbare groepen af te leiden zijn."""

from __future__ import annotations

import polars as pl
import pytest

from svo.blokken import bouw_factsheet
from svo.cohort import MIN_N, kies_opleiding, lees_instelling
from svo.regels import complement_index
from tests.synthetisch import HBO_BA, Opl, schrijf_1cho, standaard_opleidingen


def test_complement_index_verbergt_de_kleinste_zichtbare_bij_precies_een_verborgen_groep():
    assert complement_index([50, 14, 15, 5]) == 1  # 5 verborgen: ook de kleinste zichtbare (14)
    assert complement_index([50, 15, 14, 5]) == 2
    assert complement_index([20, 20, 5]) == 0  # gelijk: de eerste kleinste
    assert complement_index([50, 14, 15]) is None  # niets verborgen
    assert complement_index([50, 14, 5, 3]) is None  # twee verborgen: som is niet af te leiden
    assert complement_index([5, 3, 2]) is None  # niets zichtbaars om te verbergen
    assert complement_index([50, 0, 12]) is None  # een lege groep is geen verborgen groep
    assert complement_index([50, 0, 12, 4]) == 2


@pytest.fixture(scope="module")
def D(tmp_path_factory):
    # per cohort van 30: 1 mbo-student (5 in de pool = verborgen), 30 havo, 29 vwo
    def vo(i):
        if i == 1:
            return "mbo economie niveau 4"
        return "havo profiel economie & maatschappij" if i % 2 else "vwo algemeen"

    privacy = Opl(**{**HBO_BA.__dict__, "naam": "B Privacy", "code": "99010",
                     "cohorten": dict.fromkeys(range(2019, 2025), 60), "vooropleiding": vo})  # fmt: skip
    pad = tmp_path_factory.mktemp("privacy") / "p.csv"
    schrijf_1cho(pad, standaard_opleidingen() + [privacy])
    inst = lees_instelling(pad)
    return bouw_factsheet(inst, kies_opleiding(inst, "B Privacy"))


def test_groepenpagina_verbergt_ook_de_kleinste_zichtbare_groep(D):
    rijen = {
        q["groep"]: q
        for q in next(g for g in D["groepen"]["groepen"] if g["naam"] == "Vooropleiding")["groepen"]
    }
    assert rijen["mbo"]["toon"] is False and rijen["mbo"]["klein"] is True
    assert rijen["mbo"]["aandeel"] is None  # uit het aandeel zou n terug te rekenen zijn
    verborgen = [g for g, q in rijen.items() if not q["toon"] and not q["klein"]]
    assert len(verborgen) == 1  # de kleinste zichtbare groep, ook zonder eigen n < 10
    q = rijen[verborgen[0]]
    assert q["n"] is None and q["aandeel"] is None and q["uitval"] is None and q["lo"] is None
    zichtbaar = [q for q in rijen.values() if q["toon"]]
    assert len(zichtbaar) >= 1 and all(q["n"] >= MIN_N for q in zichtbaar)
    # het contrast mbo-tegen-havo/vwo raakt de extra verborgen groep: geen n en geen verschil
    c = next(g for g in D["groepen"]["groepen"] if g["naam"] == "Vooropleiding")["contrast"]
    if verborgen[0] in ("havo", "vwo", "mbo"):
        assert c["d"] is None and c["na"] is None and c["nb"] is None


def _na1(**aantallen: int):
    """Een cohort 2022 met per status na 1 jaar het opgegeven aantal studenten (alle waarneembaar)."""
    from svo.blokken import stand_na_1_jaar

    rijen = [
        {"jaar": 2022, "obs1": True, "st1": status.replace("_", " ")}
        for status, n in aantallen.items()
        for _ in range(n)
    ]
    return stand_na_1_jaar(pl.DataFrame(rijen), 2022)


def test_stand_na_1_jaar_verbergt_ook_de_kleinste_zichtbare_groep():
    # 5 gewisseld is verborgen: uit totaal en zichtbare groepen terug te rekenen, dus ook gestopt (20) naar overig
    n, delen = _na1(Nog_bezig=50, Uitval=20, Switch=5)
    assert n == 75
    assert [(q["groep"], q["n"]) for q in delen] == [("Nog in de opleiding", 50), ("overig", 25)]
    assert sum(q["aandeel"] for q in delen) == pytest.approx(100)


def test_stand_na_1_jaar_zonder_kleine_cel_blijft_ongemoeid():
    _, delen = _na1(Nog_bezig=50, Diploma_eigen_opleiding=10, Uitval=20, Switch=12)
    assert [(q["groep"], q["n"]) for q in delen] == [
        ("Nog in de opleiding", 60), ("Gewisseld", 12), ("Gestopt", 20)  # fmt: skip
    ]


def test_stand_na_1_jaar_met_twee_kleine_cellen_voegt_ze_samen_in_overig():
    _, delen = _na1(Nog_bezig=50, Uitval=6, Switch=4, Ander_niveau=20)
    groepen = {q["groep"]: q["n"] for q in delen}
    assert groepen == {"Nog in de opleiding": 50, "Ander niveau of elders": 20, "overig": 10}


def test_stand_na_1_jaar_met_alleen_kleine_cellen_toont_niets():
    assert _na1(Nog_bezig=4, Uitval=3)[1] == []


def test_stand_na_1_jaar_in_het_model_heeft_alleen_cellen_vanaf_min_n(D):
    e = D["eerste"]
    assert e["delen"] and all(q["n"] >= MIN_N for q in e["delen"])
    assert all(q["n"] >= MIN_N for q in e["vdelen"])
    assert e["nv"] is None or e["nv"] >= MIN_N
    assert sum(q["aandeel"] for q in e["delen"]) == pytest.approx(100)
    assert "route" not in e  # uitkomst per vooropleiding staat niet meer op pagina 3


# ---- complement in gecombineerde contrasten en de doorstroom naar een master ----------------------
def _doorstroom(naar: dict[str, int], zonder_master: int = 5) -> dict:
    """Doorstroom van bachelor A (gediplomeerden uit 2015) naar masters; `naar` = master-code -> aantal."""
    from svo.blokken import bouw_doorstroom
    from svo.cohort import verrijk
    from tests.test_definities import DIPL_BA, MASTER, ins, maak_inst

    rijen, i = [], 0
    for code, n in naar.items():
        for _ in range(n):
            i += 1
            rijen += [
                ins(f"s{i}", 2015, "A"),
                ins(f"s{i}", 2018, "A", vj=4, dj=2018, soort_dipl=DIPL_BA),
                ins(f"s{i}", 2019, code, vj=1, **MASTER),
            ]
    for _ in range(zonder_master):
        i += 1
        rijen += [ins(f"s{i}", 2015, "A"), ins(f"s{i}", 2018, "A", vj=4, dj=2018, soort_dipl=DIPL_BA)]
    inst = maak_inst(rijen, L=2022)
    coh = verrijk(inst, inst.coh_alle.filter(pl.col("code") == "A"), horizon=5)
    opl = kies_opleiding(inst, "B Opleiding A")
    return bouw_doorstroom(inst, opl, coh, coh)


def test_doorstroom_verborgen_master_is_niet_af_te_leiden_uit_totaal_en_lijst():
    # M1 en M2 zichtbaar (12 en 11), M3 verborgen (5)
    d = _doorstroom({"M1": 12, "M2": 11, "M3": 5})
    gezien = sum(x["n"] for x in d["lijst"])
    assert all(x["n"] >= MIN_N for x in d["lijst"])
    verborgen = round(d["direct"] * d["n"] / 100) - gezien
    assert verborgen == d["rest"]
    assert d["rest"] == 0 or d["rest"] >= MIN_N  # een rest onder 10 is gelijk aan de verborgen master


def test_doorstroom_zonder_zichtbare_master_toont_geen_kleine_rest_in_model():
    d = _doorstroom({"M1": 4, "M2": 3}, zonder_master=20)
    assert d["rest"] is None


def test_contrast_toont_geen_n_als_een_kleine_groep_aan_een_kant_af_te_leiden_is(tmp_path):
    # per cohort van 60: 1 vwo, 1 buitenlands (elk 5 in de pool: twee verborgen, dus geen extra
    # verborgen groep), 20 mbo, de rest havo. Contrast mbo tegen havo+vwo: n(havo+vwo) min n(havo) = vwo.
    def vo(i):
        if i == 0:
            return "vwo algemeen"
        if i == 1:
            return "overig buitenlands diploma / Europees baccalaureaat"
        return "mbo economie niveau 4" if i < 22 else "havo profiel economie & maatschappij"

    o = Opl(**{**HBO_BA.__dict__, "naam": "B Contrast", "code": "99011",
               "cohorten": dict.fromkeys(range(2019, 2025), 60), "vooropleiding": vo})  # fmt: skip
    pad = tmp_path / "c.csv"
    schrijf_1cho(pad, standaard_opleidingen() + [o])
    inst = lees_instelling(pad)
    D = bouw_factsheet(inst, kies_opleiding(inst, "B Contrast"))
    g = next(g for g in D["groepen"]["groepen"] if g["naam"] == "Vooropleiding")
    rijen = {q["groep"]: q for q in g["groepen"]}
    assert not rijen["vwo"]["toon"] and rijen["havo"]["toon"]  # opzet: vwo verborgen, havo zichtbaar
    c = g["contrast"]
    assert c["na"] is None and c["nb"] is None and c["d"] is None


def test_doorstroom_kop_verbergt_het_percentage_bij_minder_dan_min_n_doorstromers():
    # 4 van de 24 gediplomeerden gaan direct door: een percentage (17%) laat k = 4 terugrekenen
    d = _doorstroom({"M1": 4}, zonder_master=20)
    assert d["direct"] is None and d["ooit"] is None
    assert "%" not in d["kop"] and "Minder dan 10" in d["kop"]
    assert "ooit" not in d["noot"]


def test_doorstroom_kop_toont_het_percentage_bij_genoeg_aan_beide_kanten():
    d = _doorstroom({"M1": 12}, zonder_master=18)
    assert d["direct"] == pytest.approx(40) and "40%" in d["kop"]


# ---- sommen die elders staan (rendement, gestopt, bachelor bij de instelling) ---------------------
D_BLOK = {"Diploma eigen opleiding", "Diploma elders (zelfde niveau)"}


def _lekvrij(cellen: list[tuple], getoond: list[tuple], blokken: list[set]) -> bool:
    """Per blok (en de rest) is blok min getoonde cellen 0 of minstens MIN_N, overig ook."""
    n_van = {g: n for g, n in cellen if n}
    zicht = {g for g, _ in getoond if g != "overig"}
    delen = [b & set(n_van) for b in blokken] + [set(n_van) - set().union(*blokken)]
    for b in delen:
        verborgen = sum(n_van[g] for g in b if g not in zicht)
        if b & zicht and 0 < verborgen < MIN_N:
            return False
    rest = dict(getoond).get("overig", 0)
    return rest == 0 or rest >= MIN_N


def test_status_lekt_geen_verborgen_cel_via_het_rendement_op_de_horizon():
    from svo.regels import onderdruk, onderdruk_blokken

    # zoals B Tandheelkunde cohort 2019: rendement (eigen + elders = 13) staat op de tegel
    cellen = [("Diploma eigen opleiding", 12), ("Diploma elders (zelfde niveau)", 1), ("Nog bezig", 1),
              ("Ander niveau", 14), ("Uitval", 57)]  # fmt: skip
    oud = onderdruk(cellen)
    assert not _lekvrij(cellen, oud, [D_BLOK])  # 14 overig - (13 - 0 getoond) = 1 nog bezig
    nieuw = onderdruk_blokken(cellen, [D_BLOK])
    assert _lekvrij(cellen, nieuw, [D_BLOK])
    assert nieuw == [("Uitval", 57), ("overig", 28)]


def test_status_houdt_het_diploma_zichtbaar_als_de_rest_klein_is():
    from svo.regels import onderdruk, onderdruk_blokken

    # zoals B International Business Administration cohort 2019: onderdruk verstopte het diploma (14)
    # en toonde uitval; overig (22) min rendement (14) = 8 = nog bezig + ander niveau
    cellen = [("Diploma eigen opleiding", 14), ("Nog bezig", 4), ("Ander niveau", 4), ("Uitval", 89)]
    assert not _lekvrij(cellen, onderdruk(cellen), [D_BLOK])
    nieuw = onderdruk_blokken(cellen, [D_BLOK])
    assert _lekvrij(cellen, nieuw, [D_BLOK])
    assert nieuw == [("Diploma eigen opleiding", 14), ("overig", 97)]


def test_herkomst_master_lekt_eigen_bachelor_niet_via_bachelor_bij_deze_instelling():
    from svo.regels import onderdruk, onderdruk_blokken

    # zoals M Marketing 2023: samenstelling toont "bachelor bij deze instelling" (32 van 99)
    blok = {"eigen bachelor (X)", "andere bachelor van de instelling"}
    cellen = [("eigen bachelor (X)", 3), ("andere bachelor van de instelling", 29),
              ("andere wo-instelling", 17), ("hbo", 31), ("buitenland", 5), ("overig of onbekend", 14)]  # fmt: skip
    assert not _lekvrij(cellen, onderdruk(cellen), [blok])  # 32 - 29 = 3
    nieuw = onderdruk_blokken(cellen, [blok])
    assert _lekvrij(cellen, nieuw, [blok])
    assert "andere bachelor van de instelling" not in dict(nieuw)


@pytest.mark.parametrize(
    "cellen",
    [
        [("a", 50), ("b", 14), ("c", 5)],
        [("a", 50), ("b", 20), ("c", 3), ("d", 4)],
        [("a", 5), ("b", 3)],
        [("a", 50), ("b", 0), ("c", 12)],
        [("a", 30), ("b", 9), ("c", 9), ("d", 2)],
    ],
)
def test_onderdruk_blokken_zonder_blokken_is_onderdruk(cellen):
    from svo.regels import onderdruk, onderdruk_blokken

    assert onderdruk_blokken(cellen, []) == onderdruk(cellen)
