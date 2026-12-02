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


def test_stand_na_1_jaar_voegt_een_kleine_groep_samen_met_een_verwante_groep():
    # 5 gewisseld is te klein; niet naar "overig" (dat verstopte "nog in de opleiding") maar samen
    # met de verwante groep: wie na 1 jaar nog studeert, hier of in een andere opleiding
    n, delen = _na1(Nog_bezig=50, Uitval=20, Switch=5)
    assert n == 75
    assert [(q["groep"], q["n"]) for q in delen] == [("Studeert nog", 55), ("Gestopt", 20)]
    assert sum(q["aandeel"] for q in delen) == pytest.approx(100)


def test_stand_na_1_jaar_zonder_kleine_cel_blijft_ongemoeid():
    _, delen = _na1(Nog_bezig=50, Diploma_eigen_opleiding=10, Uitval=20, Switch=12)
    verwacht = [("Nog in de opleiding", 60), ("Gewisseld", 12), ("Gestopt", 20)]
    assert [(q["groep"], q["n"]) for q in delen] == verwacht


def test_stand_na_1_jaar_houdt_nog_in_de_opleiding_als_gewisseld_en_ander_niveau_samen_genoeg_zijn():
    # gewisseld (4) staat als percentage op pagina 1; ander niveau (20) is groot genoeg om
    # "andere opleiding" (24) te tonen zonder dat er iets kleins uit af te leiden is
    _, delen = _na1(Nog_bezig=50, Uitval=30, Switch=4, Ander_niveau=20)
    assert [(q["groep"], q["n"]) for q in delen] == [
        ("Nog in de opleiding", 50), ("Andere opleiding", 24), ("Gestopt", 30)]  # fmt: skip


def test_stand_na_1_jaar_met_alleen_kleine_cellen_toont_niets():
    assert _na1(Nog_bezig=4, Uitval=3)[1] == []


def test_stand_na_1_jaar_heeft_nooit_overig():
    for cellen in [{"Nog_bezig": 70, "Switch": 4, "Uitval": 449}, {"Nog_bezig": 50, "Uitval": 6, "Switch": 4, "Ander_niveau": 20},
                   {"Nog_bezig": 9, "Uitval": 40, "Switch": 9, "Ander_niveau": 9}]:  # fmt: skip
        _, delen = _na1(**cellen)
        assert "overig" not in {q["groep"] for q in delen}
        assert all(q["n"] >= MIN_N for q in delen)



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
U_BLOK = {"Uitval"}


def _status(cellen: list[tuple], blokken: list[set]) -> list[tuple]:
    from svo.blokken import STATUS_INDELINGEN
    from svo.regels import kies_indeling

    return kies_indeling(cellen, STATUS_INDELINGEN, blokken)


def _lekvrij(cellen: list[tuple], getoond: list[tuple], indelingen, blokken: list[set]) -> bool:
    """Geen nieuwe som onder MIN_N af te leiden en elk getoond segment minstens MIN_N."""
    from svo.regels import afleidbaar_klein

    segs = {naam: s for ind in indelingen for naam, s in ind}
    return all(n >= MIN_N for _, n in getoond) and not afleidbaar_klein(
        dict(cellen), [segs[g] for g, _ in getoond], blokken
    )


def test_afleidbaar_klein_vindt_een_verschil_met_een_bekende_som():
    from svo.regels import afleidbaar_klein

    n = {"a": 14, "b": 4, "c": 89}
    assert afleidbaar_klein(n, [{"a"}, {"b", "c"}], []) == []  # totaal min a = b + c: groot
    assert afleidbaar_klein(n, [{"a"}, {"b", "c"}], [{"c"}]) == [{"b"}]  # b + c min c = b
    assert afleidbaar_klein(n, [{"a"}, {"b", "c"}], [{"b"}]) == []  # b stond er al (als percentage)
    assert afleidbaar_klein({"a": 14, "b": 0, "c": 20}, [{"a"}, {"c"}], []) == []  # 0 verraadt niemand


def test_status_lekt_geen_verborgen_cel_via_het_rendement_op_de_horizon():
    from svo.blokken import STATUS_INDELINGEN

    # zoals B Tandheelkunde cohort 2019: rendement (eigen + elders = 13) staat op de tegel
    cellen = [("Diploma eigen opleiding", 12), ("Diploma elders (zelfde niveau)", 1), ("Nog bezig", 1),
              ("Ander niveau", 14), ("Uitval", 57)]  # fmt: skip
    nieuw = _status(cellen, [D_BLOK])
    assert _lekvrij(cellen, nieuw, STATUS_INDELINGEN, [D_BLOK])
    assert nieuw == [("Diploma", 13), ("Studeert nog", 15), ("Uitval", 57)]


def test_status_houdt_het_diploma_zichtbaar_als_de_rest_klein_is():
    from svo.blokken import STATUS_INDELINGEN

    # zoals B International Business Administration cohort 2019: nog bezig + ander niveau = 8
    cellen = [("Diploma eigen opleiding", 14), ("Nog bezig", 4), ("Ander niveau", 4), ("Uitval", 89)]
    nieuw = _status(cellen, [D_BLOK])
    assert _lekvrij(cellen, nieuw, STATUS_INDELINGEN, [D_BLOK])
    assert nieuw == [("Diploma eigen opleiding", 14), ("Geen diploma van deze opleiding", 97)]


def test_status_master_verstopt_gestopt_niet_in_een_groep_die_de_rest_verraadt():
    from svo.blokken import STATUS_INDELINGEN

    # zoals M Marketing cohort 2021: gestopt (33) staat als tegel; de oude aanpak toonde "overig" = 39,
    # en 39 - 33 = 6 studenten nog bezig, gewisseld of ander niveau
    cellen = [("Diploma eigen opleiding", 93), ("Nog bezig", 2), ("Switch", 2), ("Ander niveau", 2), ("Uitval", 33)]
    nieuw = _status(cellen, [D_BLOK, U_BLOK])
    assert _lekvrij(cellen, nieuw, STATUS_INDELINGEN, [D_BLOK, U_BLOK])
    assert "overig" not in dict(nieuw)


def test_herkomst_master_lekt_eigen_bachelor_niet_via_bachelor_bij_deze_instelling():
    from svo.blokken import herkomst_indelingen
    from svo.regels import kies_indeling

    # zoals M Marketing 2023: samenstelling toont "bachelor bij deze instelling" (32 van 99)
    blok = {"eigen bachelor (X)", "andere bachelor van de instelling"}
    ind = herkomst_indelingen(["eigen bachelor (X)"])
    cellen = [("eigen bachelor (X)", 3), ("andere bachelor van de instelling", 29),
              ("andere wo-instelling", 17), ("hbo", 31), ("buitenland", 5), ("overig of onbekend", 14)]  # fmt: skip
    nieuw = kies_indeling(cellen, ind, [blok])
    assert _lekvrij(cellen, nieuw, ind, [blok])
    assert nieuw == [("bachelor van deze instelling", 32), ("andere wo-instelling", 17), ("hbo", 31),
                     ("buitenland, overig of onbekend", 19)]  # fmt: skip


@pytest.mark.parametrize(
    "cellen",
    [
        [("Diploma eigen opleiding", 51), ("Diploma elders (zelfde niveau)", 2), ("Nog bezig", 16), ("Switch", 2),
         ("Ander niveau", 29), ("Uitval", 446)],
        [("Diploma eigen opleiding", 211), ("Diploma elders (zelfde niveau)", 1), ("Nog bezig", 11), ("Switch", 1),
         ("Ander niveau", 11), ("Uitval", 187)],
        [("Diploma eigen opleiding", 9), ("Nog bezig", 9), ("Switch", 9), ("Uitval", 9)],
        [("Diploma eigen opleiding", 3), ("Uitval", 40)],
    ],
)  # fmt: skip
@pytest.mark.parametrize("blokken", [[D_BLOK], [D_BLOK, U_BLOK]])
def test_status_toont_nooit_overig_en_lekt_niet(cellen, blokken):
    from svo.blokken import STATUS_INDELINGEN

    nieuw = _status(cellen, blokken)
    assert "overig" not in dict(nieuw)
    assert _lekvrij(cellen, nieuw, STATUS_INDELINGEN, blokken)


# ---- studieduur (master): jaren tot het diploma, kleine jaren samen met het volgende of vorige jaar -------------
def test_studieduur_voegt_kleine_jaren_samen_in_plaats_van_ze_te_verbergen():
    from svo.blokken import duur_verdeling

    # zoals M Marketing: 434 binnen 1 jaar, 7 na 2 jaar, 6 na 3 jaar of langer (nominaal 1 jaar)
    delen = duur_verdeling({1: 434, 2: 7, 3: 6}, nom=1, top=3)
    assert [(q["groep"], q["n"], q["nominaal"]) for q in delen] == [
        ("1 jaar", 434, True), ("2 jaar of langer", 13, False)]  # fmt: skip


def test_studieduur_toont_alles_los_als_het_kan_en_lekt_niet_via_de_kop():
    from svo.blokken import duur_verdeling

    assert [q["groep"] for q in duur_verdeling({1: 40, 2: 30, 3: 12, 4: 15}, nom=2, top=4)] == [
        "1 jaar", "2 jaar", "3 jaar", "4 jaar of langer"]  # fmt: skip
    # binnen nominaal (1 + 2 = 45) staat in de kop: 2 jaar (5) mag niet uit "1 jaar" (40) af te leiden zijn
    delen = duur_verdeling({1: 40, 2: 5, 3: 12, 4: 15}, nom=2, top=4)
    assert [(q["groep"], q["n"]) for q in delen] == [("binnen 2 jaar", 45), ("3 jaar", 12), ("4 jaar of langer", 15)]
    assert duur_verdeling({1: 4, 2: 3}, nom=1, top=3) == []
