"""Privacy tussen factsheets (`svo maak --alle`): de vergelijkingsgroep van opleiding X is "de andere
opleidingen van de instelling". Zonder maatregel volgt uit factsheet X (eigen cijfer + vergelijking) het
groepstotaal, en daarmee uit de vergelijking van een kleine opleiding Z haar eigen verborgen cijfers.
De vergelijking telt daarom alleen op wat elke andere opleiding zelf mag tonen."""

from __future__ import annotations

import pytest

from svo.blokken import NA1_BLOKKEN, NA1_INDELINGEN, bouw_factsheet, vgl_samenstelling
from svo.cohort import MIN_N, kies_opleiding, lees_instelling
from svo.regels import afleidbaar_klein, vgl_verdeling
from tests.synthetisch import HBO_BA, Opl, schrijf_1cho, standaard_opleidingen

N, W, A, G = "Nog in de opleiding", "Gewisseld", "Ander niveau of elders", "Gestopt"


def test_vergelijking_na_1_jaar_toont_geen_cel_die_een_andere_opleiding_samenvoegt():
    # opleiding 1 heeft 3 studenten op een ander niveau en voegt die zelf samen ("studeert nog");
    # opleiding 2 toont haar 20 apart. Een vergelijking met "ander niveau" = 23 zou samen met de
    # factsheet van opleiding 2 de 3 verraden.
    leden = [[(N, 40), (A, 3), (G, 20)], [(N, 50), (A, 20), (G, 30)]]
    assert vgl_verdeling(leden, NA1_INDELINGEN, NA1_BLOKKEN) == [("Studeert nog", 113), ("Gestopt", 50)]


def test_vergelijking_na_1_jaar_is_fijn_als_elke_opleiding_het_zelf_apart_toont():
    leden = [[(N, 40), (A, 12), (G, 20)], [(N, 50), (A, 20), (G, 30)]]
    assert vgl_verdeling(leden, NA1_INDELINGEN, NA1_BLOKKEN) == [(N, 90), (A, 32), (G, 50)]


def test_vergelijking_laat_een_opleiding_onder_min_n_weg():
    leden = [[(N, 4), (G, 3)], [(N, 50), (A, 20), (G, 30)]]
    assert vgl_verdeling(leden, NA1_INDELINGEN, NA1_BLOKKEN) == [(N, 50), (A, 20), (G, 30)]


def test_samenstelling_vergelijking_verraadt_geen_kleine_groep_via_overig():
    # lid 1 heeft 3 vrouwen en toont daarom geen verdeling; "man 50, overig 23" zou met de eigen 20 en
    # de 20 van lid 2 die 3 verraden (overig is hier precies de vrouwen)
    eigen = [("vrouw", 20), ("man", 20)]
    leden = [[("vrouw", 3), ("man", 30)], [("vrouw", 20), ("man", 20)]]
    assert vgl_samenstelling(eigen, leden) == []


def test_samenstelling_vergelijking_toont_groepen_die_iedereen_apart_toont():
    eigen = [("vrouw", 20), ("man", 20)]
    leden = [[("vrouw", 13), ("man", 30)], [("vrouw", 20), ("man", 20)]]
    assert vgl_samenstelling(eigen, leden) == [("vrouw", 33), ("man", 50)]


def test_samenstelling_vergelijking_volgt_de_eigen_indeling():
    # deze opleiding toont mbo niet apart (4): dan ook de vergelijking niet, anders volgt de eigen 4
    # uit vergelijking plus groepstotaal (af te leiden uit een andere factsheet)
    eigen = [("havo", 30), ("mbo", 4), ("vwo", 30), ("buitenlands", 12)]  # toont: havo, vwo, overig 16
    leden = [[("havo", 30), ("mbo", 20), ("vwo", 30), ("buitenlands", 10)],
             [("havo", 25), ("mbo", 15), ("vwo", 25), ("buitenlands", 10)]]  # fmt: skip
    assert vgl_samenstelling(eigen, leden) == [("havo", 55), ("vwo", 55), ("overig", 55)]


@pytest.fixture(scope="module")
def drie(tmp_path_factory):
    """Drie hbo-bachelors: twee van 30 per cohort (een standaard plus een tweede) en een kleine van 8."""
    groot = Opl(**{**HBO_BA.__dict__, "naam": "B Groot", "code": "99031", "cohorten": dict.fromkeys(range(2019, 2025), 30)})
    klein = Opl(**{**HBO_BA.__dict__, "naam": "B Klein", "code": "99032", "cohorten": dict.fromkeys(range(2019, 2025), 8)})
    pad = schrijf_1cho(tmp_path_factory.mktemp("drie") / "d.csv", standaard_opleidingen() + [groot, klein])
    inst = lees_instelling(pad)
    return {n: bouw_factsheet(inst, kies_opleiding(inst, n)) for n in ("B Fixture Bedrijf", "B Groot", "B Klein")}


def test_kleine_opleiding_is_niet_terug_te_rekenen_uit_de_vergelijkingen(drie):
    # zonder maatregel: nv(Groot) - n(Bedrijf) = 8 = n(Klein), en nv(Klein) - nv(Groot) idem
    a, b, k = (drie[n]["kerncijfers"][1] for n in ("B Fixture Bedrijf", "B Groot", "B Klein"))
    assert a["nv"] == b["n"] and b["nv"] == a["n"]  # de kleine opleiding telt niet mee
    assert k.get("leeg") or k["nv"] == a["n"] + b["n"]
    # exacte toets: onbekenden n(Bedrijf), n(Groot), n(Klein); gepubliceerd: eigen n en elke nv
    tot = {"B Fixture Bedrijf": a["n"], "B Groot": b["n"], "B Klein": 8}
    gepubliceerd = [{"B Fixture Bedrijf"}, {"B Groot"}, {"B Fixture Bedrijf", "B Groot"}]
    assert not afleidbaar_klein(tot, gepubliceerd, [], totaal_bekend=False)


def test_stapelbalken_van_de_vergelijking_tellen_de_kleine_opleiding_niet(drie):
    for naam, D in drie.items():
        e = D["eerste"]
        if e["nv"] is not None:
            assert e["nv"] % 30 == 0 and e["nv"] >= MIN_N, naam  # alleen de opleidingen van 30
