"""Privacy tussen factsheets (`svo maak --alle`): de vergelijkingsgroep van opleiding X is "de andere
opleidingen van de instelling". Telt de vergelijking een cel mee die een andere opleiding Z zelf verbergt,
dan volgt die cel uit twee factsheets: vergelijking(X) - vergelijking(Y) = eigen(Y) - eigen(X), of uit
de vergelijking min de cellen die de andere opleidingen wel tonen.

Regel: de vergelijking telt per getal (groep, segment, percentage) alleen de opleidingen die dat getal zelf
tonen, in teller en noemer. Dan is elk getal van de vergelijking na te rekenen uit de andere factsheets en
voegt het niets toe, ook niet in combinatie. De exacte toets hieronder rekent dat na op de demobestanden:
uit de gepubliceerde factsheets (wat een lezer ziet) volgt elke vergelijking precies."""

from __future__ import annotations

import os
from fractions import Fraction
from pathlib import Path

import pytest

from svo.blokken import (
    NA1_BLOKKEN,
    NA1_INDELINGEN,
    STATUS_INDELINGEN,
    bouw_factsheet,
    sam_rijen,
    vgl_samenstelling,
)
from svo.cli import alle_opleidingen
from svo.cohort import MIN_N, STATUSSEN, kies_opleiding, lees_instelling
from svo.regels import afleidbaar_klein, getoond_verdeling, vgl_verdeling
from tests.synthetisch import HBO_BA, Opl, schrijf_1cho, standaard_opleidingen

N, W, A, G = "Nog in de opleiding", "Gewisseld", "Ander niveau of elders", "Gestopt"
ROOT = Path(__file__).resolve().parents[1]


def lid(d: list[tuple], indelingen=NA1_INDELINGEN, bekend=NA1_BLOKKEN) -> tuple[list[tuple], list[set]]:
    """Een andere opleiding die dit cohort zelf toont (met uitval en switch op haar pagina 1)."""
    return d, getoond_verdeling(d, indelingen, bekend, bekend)


# ---- stapelbalken ----------------------------------------------------------------------------------------------
def test_vergelijking_na_1_jaar_toont_geen_cel_die_een_andere_opleiding_samenvoegt():
    # opleiding 1 heeft 3 studenten op een ander niveau en voegt die zelf samen ("studeert nog");
    # opleiding 2 toont haar 20 apart. Een vergelijking met "ander niveau" = 23 zou samen met de
    # factsheet van opleiding 2 de 3 verraden. Zonder opleiding 1 telt de vergelijking te weinig studenten.
    leden = [lid([(N, 40), (A, 3), (G, 20)]), lid([(N, 50), (A, 20), (G, 30)])]
    assert vgl_verdeling(leden, NA1_INDELINGEN) == ([("Studeert nog", 113), ("Gestopt", 50)], 163, 163)


def test_vergelijking_na_1_jaar_is_fijn_als_elke_opleiding_het_zelf_apart_toont():
    leden = [lid([(N, 40), (A, 12), (G, 20)]), lid([(N, 50), (A, 20), (G, 30)])]
    assert vgl_verdeling(leden, NA1_INDELINGEN)[0] == [(N, 90), (A, 32), (G, 50)]


def test_een_kleine_opleiding_die_samenvoegt_maakt_de_vergelijking_niet_grof():
    # de kleine opleiding toont "ander niveau" niet; ze valt weg uit teller en noemer, de rest blijft fijn
    leden = [lid([(N, 500), (W, 100), (A, 50), (G, 200)]), lid([(N, 40), (A, 3), (G, 20)])]
    assert vgl_verdeling(leden, NA1_INDELINGEN) == ([(N, 500), (W, 100), (A, 50), (G, 200)], 850, 913)


def test_vergelijking_laat_een_opleiding_onder_min_n_weg():
    leden = [lid([(N, 4), (G, 3)]), lid([(N, 50), (A, 20), (G, 30)])]
    assert vgl_verdeling(leden, NA1_INDELINGEN)[0] == [(N, 50), (A, 20), (G, 30)]


def test_vergelijking_telt_geen_opleiding_die_dit_cohort_zelf_niet_toont():
    leden = [([(N, 50), (A, 20), (G, 30)], []), lid([(N, 60), (A, 20), (G, 30)])]
    assert vgl_verdeling(leden, NA1_INDELINGEN) == ([(N, 60), (A, 20), (G, 30)], 110, 110)


# ---- samenstelling ---------------------------------------------------------------------------------------------
def test_samenstelling_telt_per_groep_alleen_opleidingen_die_hem_zelf_tonen():
    # instelling met honderden eerstejaars: twee opleidingen verbergen "20" (3 en 4), de rest toont het.
    # Vroeger: "–"; nu het aandeel over de opleidingen die 20-jarigen zelf tonen.
    orde = ["18 of jonger", "19", "20", "21 of ouder"]
    groot = [sam_rijen([("18 of jonger", 100), ("19", 80), ("20", 40), ("21 of ouder", 30)], orde)] * 3
    klein = [sam_rijen([("18 of jonger", 30), ("19", 20), ("20", n), ("21 of ouder", 12)], orde) for n in (3, 4)]
    v = vgl_samenstelling(orde, groot + klein)
    assert v["20"] == pytest.approx(100 * 120 / 750)  # alleen de drie grote: 3 x 40 van 3 x 250
    assert v["19"] == pytest.approx(100 * 280 / (750 + 65 + 66))  # alle vijf tonen 19
    assert v["overig"] == 0  # alleen de grote tonen alle vier rijen; hun rest is 0


def test_samenstelling_overig_alleen_over_opleidingen_die_alle_rijen_tonen():
    orde = ["havo", "vwo", "mbo", "ho", "buitenlands", "overig", "onbekend"]
    vast = {"havo", "vwo", "mbo"}
    a = sam_rijen([("havo", 30), ("vwo", 30), ("mbo", 20), ("ho", 4), ("buitenlands", 10)], orde, vast)
    b = sam_rijen([("havo", 25), ("vwo", 3), ("mbo", 15), ("buitenlands", 10)], orde, vast)  # vwo verborgen
    assert a == ({"havo": 30, "vwo": 30, "mbo": 20}, 94)  # ho (4) en buitenlands (complement) onder overig
    v = vgl_samenstelling(["havo", "vwo", "mbo"], [a, b])
    assert v["vwo"] == pytest.approx(100 * 30 / 94)  # b toont vwo niet
    assert v["havo"] == pytest.approx(100 * 55 / 147)
    assert v["overig"] == pytest.approx(100 * 14 / 94)  # alleen a: 94 - 80


def test_samenstelling_toont_een_lege_vaste_groep_als_0():
    r, n = sam_rijen([("havo", 40), ("vwo", 30)], ["havo", "vwo", "mbo", "ho", "overig", "onbekend"], {"havo", "vwo", "mbo"})
    assert r == {"havo": 40, "vwo": 30, "mbo": 0} and n == 70


def test_samenstelling_zonder_kenmerk_telt_niet_mee():
    assert sam_rijen([("vrouw", 3), ("man", 30)], ["vrouw", "man"]) is None  # 3 en dan ook de rest: niets
    v = vgl_samenstelling(["vrouw", "man"], [None, sam_rijen([("vrouw", 20), ("man", 20)], ["vrouw", "man"])])
    assert v == {"vrouw": 50, "man": 50, "overig": 0}


# ---- kerncijfers: een kleine opleiding telt niet mee -----------------------------------------------------------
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


# ---- exacte toets op de demobestanden: elke vergelijking volgt uit de andere factsheets ------------------------
DEMOS = {
    "wo": ROOT / "data" / "demo" / "DEMO_wo_99DU_1cho.csv",
    "hbo": ROOT / "data" / "demo" / "DEMO_hbo_99DH_1cho.csv",
    "oud": Path(os.environ.get("SVO_DEMO", r"C:\Users\Aslam\Projects\staat-van-onderwijsinstelling\data\EV299XX24_DEMO_enriched.csv")),
}


@pytest.fixture(scope="module", params=list(DEMOS))
def factsheets(request):
    """Alle factsheets van een instelling (elke opleiding in elke vorm), per vergelijkingsgroep."""
    pad = DEMOS[request.param]
    if not pad.exists():
        pytest.skip(f"demobestand ontbreekt: {pad} (maak het met `svo demodata`)")
    inst = lees_instelling(pad)
    alle = {}
    for naam in alle_opleidingen(inst):
        try:
            vormen = kies_opleiding(inst, naam).vormen
        except ValueError:
            continue
        for vorm, _ in vormen:
            try:
                D = bouw_factsheet(inst, kies_opleiding(inst, naam, vorm))
            except ValueError:
                continue
            m = D["meta"]
            alle[(m["croho"], vorm)] = D
    groepen: dict[tuple, list[dict]] = {}
    for D in alle.values():
        m = D["meta"]
        groepen.setdefault((m["type"], m["vorm"], m["nominaal"]), []).append(D)
    return [(D, [Y for Y in groep if Y is not D]) for groep in groepen.values() for D in groep]


def oplos(vergelijkingen: list[tuple[set, int]], doel: set, cellen: list[str]) -> Fraction | None:
    """De som over `doel` als die exact volgt uit de vergelijkingen (som over een verzameling = waarde), anders None."""
    basis: list[tuple[int, list[Fraction], Fraction]] = []  # rijen in gereduceerde trapvorm: (spil, vector, waarde)
    for s, w in vergelijkingen:
        v, val = [Fraction(int(c in s)) for c in cellen], Fraction(w)
        for k, bv, bw in basis:
            if v[k]:
                f = v[k]
                v, val = [a - f * b for a, b in zip(v, bv, strict=True)], val - f * bw
        k = next((i for i, a in enumerate(v) if a), None)
        if k is None:
            continue
        f = v[k]
        v, val = [a / f for a in v], val / f
        basis = [(kb, [a - bv[k] * b for a, b in zip(bv, v, strict=True)], bw - bv[k] * val) if bv[k] else (kb, bv, bw)
                 for kb, bv, bw in basis] + [(k, v, val)]  # fmt: skip
    t, tw = [Fraction(int(c in doel)) for c in cellen], Fraction(0)
    for k, bv, bw in basis:
        if t[k]:
            f = t[k]
            t, tw = [a - f * b for a, b in zip(t, bv, strict=True)], tw + f * bw
    return tw if not any(t) else None


def namen(indelingen) -> dict[str, set]:
    return {naam: s for ind in indelingen for naam, s in ind}


def _tegel(Y: dict, wat: str, jaar: int) -> tuple[float, int] | None:
    k = next((x for x in Y["kerncijfers"] if x["id"] == wat), None)
    return None if k is None or k.get("leeg") or k["jaar"] != jaar else (k["o"], k["n"])


def _stapel_verg(stapel: dict, indelingen, bekend: list[tuple[set, tuple[float, int] | None]]) -> list[tuple[set, int]]:
    """Wat een lezer uit een stapelbalk (en de cijfers van hetzelfde cohort elders) als sommen kent."""
    nm = namen(indelingen)
    cellen = set().union(*nm.values())
    uit = [(cellen, stapel["n"])] + [(nm[q["groep"]], round(q["aandeel"] * stapel["n"] / 100)) for q in stapel["delen"]]
    uit += [(s, round(x[0] * x[1] / 100)) for s, x in bekend if x is not None and x[1] == stapel["n"]]  # zelfde groep
    if stapel["delen"]:  # wat de getoonde segmenten niet dekken is 0
        gedekt = set().union(*(nm[q["groep"]] for q in stapel["delen"]))
        uit += [({c}, 0) for c in cellen - gedekt]
    return uit


def _controleer_stapel(X: dict, eigen: dict | None, leden: list[tuple[dict | None, list]], indelingen) -> None:
    if eigen is None or eigen["nv"] is None:
        return
    nm, cellen = namen(indelingen), sorted(set().union(*namen(indelingen).values()))
    tot, som = 0, {q["groep"]: 0 for q in eigen["vdelen"]}
    for st, verg in leden:
        if st is None or st["jaar"] != eigen["jaar"]:
            continue
        waarden = {g: oplos(verg, nm[g], cellen) for g in som}
        if any(w is None for w in waarden.values()):
            continue  # deze opleiding toont deze indeling niet: telt niet mee
        tot += st["n"]
        for g, w in waarden.items():
            som[g] += w
    naam = X["meta"]["opleiding"]
    assert tot == eigen["nv"], f"{naam}: n van de vergelijking volgt niet uit de andere factsheets"
    for q in eigen["vdelen"]:
        assert som[q["groep"]] == q["n"], f"{naam}: {q['groep']} volgt niet uit de andere factsheets"


def test_vergelijking_volgt_exact_uit_de_andere_factsheets(factsheets):
    for X, leden in factsheets:
        naam, master = X["meta"]["opleiding"], X["meta"]["master"]
        # samenstelling: per rij de opleidingen die die rij zelf tonen (aandeel en n van hun samenstelling)
        for dim in X["instroom"]["samenstelling"]["dims"]:
            losse = [g["groep"] for g in dim["groepen"] if g["groep"] != "overig"]
            ys = []
            for Y in leden:
                sY = Y["instroom"]["samenstelling"]
                dY = next((d for d in sY["dims"] if d["naam"] == dim["naam"]), None)
                if dY is not None:
                    ys.append(({g["groep"]: round(g["o"] * sY["n"] / 100) for g in dY["groepen"] if g["groep"] != "overig"}, sY["n"]))
            for g in dim["groepen"]:
                mee = [(r[g["groep"]], n) for r, n in ys if g["groep"] in r] if g["groep"] != "overig" else \
                      [(n - sum(r[x] for x in losse), n) for r, n in ys if all(x in r for x in losse)]  # fmt: skip
                noemer = sum(n for _, n in mee)
                verwacht = 100 * sum(k for k, _ in mee) / noemer if noemer >= MIN_N else None
                assert g["v"] == pytest.approx(verwacht), f"{naam}, {dim['naam']} {g['groep']}"
        # stapelbalken na 1 jaar en op nominaal + 1
        if X["eerste"] is not None:
            _controleer_stapel(X, X["eerste"], [
                (Y["eerste"], _stapel_verg(Y["eerste"], NA1_INDELINGEN,
                                           [({G}, _tegel(Y, "uitval", Y["eerste"]["jaar"])), ({W}, _tegel(Y, "switch", Y["eerste"]["jaar"]))]))
                if Y["eerste"]["jaar"] is not None else (None, [])
                for Y in leden], NA1_INDELINGEN)  # fmt: skip
        sn, h = X["succes"]["status_nieuw"], X["succes"]["horizon"]
        st_leden = []
        for Y in leden:
            sY = Y["succes"]["status_nieuw"]
            if sY is None:
                st_leden.append((None, []))
                continue
            r = next((x for x in Y["succes"]["rend"] if x["k"] == h and not x["leeg"] and x["jaar"] == sY["jaar"]), None)
            bekend = [({STATUSSEN[0], STATUSSEN[1]}, (r["o"], r["n"]) if r else None)]
            if master:
                bekend.append(({STATUSSEN[5]}, _tegel(Y, "uitval", sY["jaar"])))
            st_leden.append((sY, _stapel_verg(sY, STATUS_INDELINGEN, bekend)))
        _controleer_stapel(X, sn, st_leden, STATUS_INDELINGEN)
        # doorstroom: de andere opleidingen met hun eigen doorstroom (percentage en n)
        door = X["succes"]["door"]
        if door and not door.get("leeg"):
            ys = [Y["succes"]["door"] for Y in leden if Y["succes"]["door"] and not Y["succes"]["door"].get("leeg")]
            noemer = sum(d["n"] for d in ys)
            verwacht = 100 * sum(round(d["direct"] * d["n"] / 100) for d in ys) / noemer if noemer >= MIN_N else None
            assert door["vgl"] == pytest.approx(verwacht), f"{naam}: doorstroom"


def test_vergelijking_toont_gewone_groepen_bij_een_grote_instelling(factsheets):
    # 19- en 20-jarigen bij een instelling met honderden eerstejaars: nooit "–" in de vergelijking
    for X, leden in factsheets:
        if sum(Y["instroom"]["samenstelling"]["n"] or 0 for Y in leden) < 1000:
            continue
        for dim in X["instroom"]["samenstelling"]["dims"]:
            for g in dim["groepen"]:
                if dim["naam"] in ("Geslacht", "Leeftijd") and g["o"] >= 10:
                    assert g["v"] is not None, f"{X['meta']['opleiding']}: {dim['naam']} {g['groep']}"
