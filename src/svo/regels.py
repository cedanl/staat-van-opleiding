"""Statistiek (Wilson-interval, verschil van proporties), vensters en de vaste regels voor "wat valt op".

Geen AI: een regel slaat alleen aan bij genoeg studenten (MIN_N_REGEL), een effect boven de drempel
en een 95%-betrouwbaarheidsinterval zonder nul. Score = effect / drempel * gewicht.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from .cohort import MIN_N
from .opmaak import is_na, nl, pct, periode, pp

MIN_N_REGEL = 30  # een regel kijkt alleen naar groepen met minstens zoveel studenten
POOL = 3  # gepoold venster: de laatste 3 waarneembare cohorten
SPARK = 6  # aantal cohorten in een sparkline (zonder n per punt)
# Gewichten van de regels. Afwijking nu (nieuwste cohort, dan gepoold) tegen de vergelijkingsgroep
# weegt zwaarder dan een trend.
GEWICHT = {
    "uitval_nieuw": 1.5,
    "uitval_vgl": 1.2,
    "rend_nieuw": 1.4,
    "rend_vgl": 1.1,
    "switch_nieuw": 0.9,
    "switch_vgl": 0.7,
    "groep_kloof": 1.0,
    "instroom": 0.9,
    "uitval_trend": 0.6,
    "rend_trend": 0.5,
}
# van elke indicator komt maar een afwijkingsregel (nieuwste of gepoold) in "wat valt op"
INDICATOR = {
    "uitval_nieuw": "uitval", "uitval_vgl": "uitval", "rend_nieuw": "rend", "rend_vgl": "rend",
    "switch_nieuw": "switch", "switch_vgl": "switch",
}  # fmt: skip


# ---- statistiek -------------------------------------------------------------------------------------------------
def wilson(k: float, n: float | None, z: float = 1.96) -> tuple[float | None, float | None]:
    """Wilson-interval (95%) voor een proportie, in procenten."""
    if is_na(n) or n == 0:
        return (None, None)
    p = k / n
    m = (p + z**2 / (2 * n)) / (1 + z**2 / n)
    h = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / (1 + z**2 / n)
    return (100 * (m - h), 100 * (m + h))


def verschil(k1, n1, k2, n2, z: float = 1.96) -> dict:
    """Verschil van twee proporties met 95%-BI (normale benadering), in procentpunt."""
    if is_na(n1) or is_na(n2) or n1 == 0 or n2 == 0:
        return {"d": None, "lo": None, "hi": None, "zeker": False}
    p1, p2 = k1 / n1, k2 / n2
    se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    d = 100 * (p1 - p2)
    h = 100 * z * se
    return {"d": d, "lo": d - h, "hi": d + h, "zeker": (d - h) > 0 or (d + h) < 0}


def onderdruk(groepen: list[tuple], overig: str = "overig") -> list[tuple]:
    """Privacy voor een verdeling (stapel, 100%-balk): cellen onder MIN_N gaan naar "overig".

    Is "overig" daarna zelf 1..MIN_N-1, dan gaat ook de kleinste getoonde cel erbij, zodat geen
    cel uit het totaal af te leiden is (complement). `groepen` is een lijst (groep, n).
    """
    d = [(g, int(n)) for g, n in groepen if n is not None and n > 0]
    klein = [n < MIN_N or g == overig for g, n in d]  # een bestaande groep "overig" telt mee in de rest
    if not any(klein):
        return d
    rest = sum(n for (_, n), kl in zip(d, klein, strict=True) if kl)
    d = [x for x, kl in zip(d, klein, strict=True) if not kl]
    while 0 < rest < MIN_N and d:
        i = min(range(len(d)), key=lambda q: d[q][1])  # eerste kleinste
        rest += d[i][1]
        del d[i]
    if rest > 0:
        d.append((overig, rest))
    if sum(n for _, n in d) < MIN_N or all(g == overig for g, _ in d):
        return []  # alleen "overig" over: niets te tonen
    return d


def _rang(rijen: list[list[int]]) -> int:
    """Rang van een kleine 0/1-matrix (exact, met breuken)."""
    from fractions import Fraction

    m = [[Fraction(x) for x in r] for r in rijen]
    rang, kol = 0, len(m[0]) if m else 0
    for c in range(kol):
        p = next((i for i in range(rang, len(m)) if m[i][c] != 0), None)
        if p is None:
            continue
        m[rang], m[p] = m[p], m[rang]
        for i in range(len(m)):
            if i != rang and m[i][c] != 0:
                f = m[i][c] / m[rang][c]
                m[i] = [a - f * b for a, b in zip(m[i], m[rang], strict=True)]
        rang += 1
    return rang


def afleidbaar_klein(
    n_van: dict[str, int], getoond: list[set], bekend: list[set], totaal_bekend: bool = True
) -> list[set]:
    """Sommen van cellen tussen 1 en MIN_N - 1 die de getoonde segmenten erbij af te leiden maken.

    `bekend`: sommen die elders in het factsheet (als percentage met n) staan, zoals rendement of uitval;
    het totaal is bekend tenzij `totaal_bekend=False`. Wat al uit `bekend` (en het totaal) volgt, telt niet
    als nieuw lek (dat staat er al). Lege cellen tellen als bekend (0 verraadt niemand).
    Exact: elke deelverzameling van cellen wordt getoetst (een factsheet heeft hooguit een handvol cellen).
    """
    from itertools import combinations

    cellen = [g for g, n in n_van.items() if n > 0]
    vec = lambda s: [1 if g in s else 0 for g in cellen]
    oud = ([vec(set(cellen))] if totaal_bekend else []) + [vec(b) for b in bekend if set(b) & set(cellen)]
    if not oud:
        oud = [[0] * len(cellen)]
    nieuw = oud + [vec(s) for s in getoond if set(s) & set(cellen)]
    r_oud, r_nieuw = _rang(oud), _rang(nieuw)
    lek = []
    for k in range(1, len(cellen) + 1):
        for t in combinations(cellen, k):
            som_t = sum(n_van[g] for g in t)
            if not 0 < som_t < MIN_N:
                continue
            v = vec(set(t))
            if _rang(nieuw + [v]) == r_nieuw and _rang(oud + [v]) > r_oud:
                lek.append(set(t))
    return lek


def kies_indeling(
    groepen: list[tuple], indelingen: list[list[tuple[str, set]]], bekend: list[set] = ()
) -> list[tuple]:
    """Privacy voor een verdeling met inhoudelijk logische samenvoegingen in plaats van "overig".

    `indelingen` gaat van fijn naar grof; elke indeling is een lijst (naam, groepen) die samen alle
    groepen dekken. De eerste indeling waarin elk getoond segment minstens MIN_N telt en geen nieuwe
    som onder MIN_N af te leiden is (`afleidbaar_klein`), wint. Lege segmenten vallen weg. Geen
    passende indeling of een totaal onder MIN_N: een lege lijst (het template toont dan niets).
    """
    i = kies_index(groepen, indelingen, bekend)
    return [] if i is None else segmenten(groepen, indelingen[i])


def segmenten(groepen: list[tuple], indeling: list[tuple[str, set]]) -> list[tuple]:
    """De niet-lege segmenten (naam, n) van een indeling."""
    n_van = {g: int(n) for g, n in groepen if n is not None and n > 0}
    segs = [(naam, sum(n_van.get(g, 0) for g in s)) for naam, s in indeling]
    return [x for x in segs if x[1] > 0]


def kies_index(groepen: list[tuple], indelingen: list[list[tuple[str, set]]], bekend: list[set] = ()) -> int | None:
    """De index van de indeling die `kies_indeling` kiest, of None."""
    n_van = {g: int(n) for g, n in groepen if n is not None and n > 0}
    if sum(n_van.values()) < MIN_N:
        return None
    for i, indeling in enumerate(indelingen):
        gedekt = set().union(*(s for _, s in indeling))
        if set(n_van) - gedekt:
            raise ValueError(f"indeling dekt {sorted(set(n_van) - gedekt)} niet")
        segs = [(s, sum(n_van.get(g, 0) for g in s)) for _, s in indeling]
        segs = [x for x in segs if x[1] > 0]
        if any(n < MIN_N for _, n in segs):
            continue
        if afleidbaar_klein(n_van, [s for s, _ in segs], list(bekend)):
            continue
        return i
    return None


def in_span(sommen: list[set], doel: set, cellen: list[str]) -> bool:
    """Volgt de som over `doel` uit de bekende sommen `sommen` (lineair, exact)?"""
    vec = lambda s: [1 if g in s else 0 for g in cellen]
    basis = [vec(s) for s in sommen] or [[0] * len(cellen)]
    return _rang(basis + [vec(doel)]) == _rang(basis)


DEKKING = 2 / 3  # een vergelijkingsbalk telt minstens dit deel van de studenten, anders een grovere indeling


def getoond_verdeling(
    groepen: list[tuple], indelingen: list[list[tuple[str, set]]], bekend: list[set], gepubliceerd: list[set]
) -> list[set]:
    """Wat een opleiding in haar eigen factsheet over deze verdeling toont, als sommen van groepen.

    Het totaal, de sommen uit `gepubliceerd` (die elders in haar factsheet staan voor hetzelfde cohort,
    zoals uitval en switch) en, als ze de verdeling toont, haar segmenten en de lege groepen (0).
    `bekend` zijn de sommen waarmee ze zelf haar indeling kiest (`kies_index`). Onder MIN_N: niets.
    """
    n_van = {g: int(n) for g, n in groepen if n}
    if sum(n_van.values()) < MIN_N:
        return []
    cellen = list(dict.fromkeys(g for ind in indelingen for _, s in ind for g in s))
    sp = [set(cellen), *gepubliceerd]
    i = kies_index(list(n_van.items()), indelingen, bekend)
    if i is not None:  # de getoonde segmenten; een segment dat ontbreekt is leeg, dus elke groep erin is 0
        # (een lege groep binnen een getoond segment is niet te zien: die telt niet als bekend)
        segs = [s for _, s in indelingen[i]]
        sp += segs + [{g} for s in segs if not any(n_van.get(g) for g in s) for g in s]
    return sp


def vgl_verdeling(
    leden: list[tuple[list[tuple], list[set]]], indelingen: list[list[tuple[str, set]]]
) -> tuple[list[tuple], int, int]:
    """De verdeling van de vergelijkingsgroep als som van wat de andere opleidingen zelf tonen.

    `leden`: per andere opleiding de aantallen (groep, n) in hetzelfde cohort en wat die opleiding daarover
    zelf toont (`getoond_verdeling`; leeg als ze dit cohort niet toont). Een opleiding telt mee in een
    indeling als elk segment uit haar eigen factsheet volgt; de vergelijking is dan een som van bekende
    getallen en voegt niets toe aan wat de factsheets samen al tonen (ook niet in combinatie).
    De indeling is de fijnste die minstens DEKKING van de studenten meetelt, anders die met de meeste.
    Elk getoond segment telt minstens MIN_N. Geeft (segmenten, n van de meegetelde opleidingen, n van alle
    opleidingen die dit cohort zelf tonen).
    """
    leden = [({g: int(n) for g, n in d if n}, sp) for d, sp in leden]
    leden = [(d, sp) for d, sp in leden if sum(d.values()) >= MIN_N and sp]  # alleen wie dit cohort zelf toont
    n_alle = sum(sum(d.values()) for d, _ in leden)
    cellen = list(dict.fromkeys(g for ind in indelingen for _, s in ind for g in s))
    beste = None
    for i, indeling in enumerate(indelingen):
        mee = [d for d, sp in leden if all(in_span(sp, s, cellen) for _, s in indeling)]
        n_mee = sum(sum(d.values()) for d in mee)
        segs = segmenten([(g, sum(d.get(g, 0) for d in mee)) for g in cellen], indeling)
        if n_mee < MIN_N or any(n < MIN_N for _, n in segs):  # een smal segment is onleesbaar en hoort niet in de export
            continue
        if beste is None or n_mee > beste[2]:
            beste = (i, mee, n_mee)
        if n_mee >= DEKKING * n_alle:
            beste = (i, mee, n_mee)
            break
    if beste is None:
        return [], 0, n_alle
    i, mee, n_mee = beste
    som: dict[str, int] = {}
    for d in mee:
        for g, n in d.items():
            som[g] = som.get(g, 0) + n
    return segmenten(list(som.items()), indelingen[i]), n_mee, n_alle


def complement_index(ns: list[int]) -> int | None:
    """Welke groep moet extra verborgen worden omdat precies een groep verborgen is?

    Is er precies een groep met 0 < n < MIN_N, dan is die uit het totaal en de zichtbare
    groepen af te leiden. Geef dan de index van de kleinste zichtbare groep (de eerste bij
    gelijke stand), anders None. Lege groepen (n = 0) tellen niet als verborgen.
    """
    if sum(1 for n in ns if 0 < n < MIN_N) != 1:
        return None
    zicht = [i for i, n in enumerate(ns) if n >= MIN_N]
    return min(zicht, key=lambda i: ns[i]) if zicht else None


# ---- vensters ---------------------------------------------------------------------------------------------------
def p100(k, n):
    """Percentage k/n, of None als n ontbreekt of onder MIN_N ligt."""
    if is_na(n) or n < MIN_N:
        return None
    return 100 * k / n


def som(pc: dict[int, dict], jaren, kol: str) -> int:
    """Som van een teller over de gegeven jaren; ontbrekende waarden tellen niet mee (na.rm)."""
    return sum(pc[j][kol] for j in jaren if j in pc and pc[j].get(kol) is not None)


def laatste_obs(pc: dict[int, dict], nkol: str):
    """Laatste cohortjaar met minstens MIN_N waarneembare studenten, of None."""
    j = [jr for jr, x in pc.items() if x.get(nkol) is not None and x[nkol] >= MIN_N]
    return max(j) if j else None


def venster(pc_o: dict, pc_v: dict, kkol: str, nkol: str) -> dict | None:
    """Een vensterconventie: laatste cohort plus de laatste POOL cohorten samen, altijd met n."""
    j = laatste_obs(pc_o, nkol)
    if j is None:
        return None
    jj = list(range(j - POOL + 1, j + 1))
    k3, n3 = som(pc_o, jj, kkol), som(pc_o, jj, nkol)
    zicht = [y for y in jj if y in pc_o and pc_o[y].get(nkol) is not None]
    kv3, nv3 = som(pc_v, jj, kkol), som(pc_v, jj, nkol)
    return {
        "jaar": j,
        "van": min(jj),
        "tot": j,
        "periode": periode(zicht),
        "o": p100(pc_o[j][kkol], pc_o[j][nkol]),
        "n": pc_o[j][nkol],
        "o3": p100(k3, n3),
        "n3": n3,
        "k3": k3,
        "v3": p100(kv3, nv3),
        "nv3": nv3,
        "kv3": kv3,
    }


def nieuwste(pc_o: dict, pc_v: dict, kkol: str, nkol: str) -> dict | None:
    """Het nieuwste waarneembare cohort tegen de vergelijkingsgroep, plus sparkline en context.

    Bouwt op `venster` (gepoold) en voegt toe: het cohortpercentage van de vergelijkingsgroep (`v`, `nv`),
    het gepoolde gemiddelde van de POOL cohorten ervoor (`voor`) en een sparkline van de laatste
    SPARK cohorten (alleen percentages; punten onder MIN_N zijn None en dragen geen n).
    `k` en `kv` (tellers) zijn voor de regels; ze horen niet in de export.
    """
    w = venster(pc_o, pc_v, kkol, nkol)
    if w is None:
        return None
    j = w["jaar"]
    pv = pc_v.get(j, {})
    nv = pv.get(nkol)
    kv = pv.get(kkol)
    ervoor = list(range(j - POOL, j))
    w.update(
        k=pc_o[j][kkol],
        kv=kv,
        v=p100(kv, nv) if not is_na(nv) else None,
        nv=nv,
        voor=p100(som(pc_o, ervoor, kkol), som(pc_o, ervoor, nkol)),
        spark=[
            {"jaar": y, "v": p100(pc_o[y][kkol], pc_o[y][nkol]) if y in pc_o else None}
            for y in range(j - SPARK + 1, j + 1)
        ],
    )
    return w


def nieuw_export(w: dict | None) -> dict | None:
    """De velden van `nieuwste` die in het model en de export mogen: geen tellers, geen n onder MIN_N."""
    if w is None:
        return None

    def n_of_none(n):
        return None if is_na(n) or n < MIN_N else n

    return {
        "jaar": w["jaar"],
        "n": w["n"],
        "o": w["o"],
        "v": w["v"],
        "nv": n_of_none(w["nv"]),
        "voor": w["voor"],
        "spark": w["spark"],
        "o3": w["o3"],
        "n3": w["n3"],
        "v3": w["v3"],
        "nv3": n_of_none(w["nv3"]),
        "venster": w["periode"],
    }


def venster_tekst(w: dict | None) -> str:
    if w is None:
        return ""
    return (
        f"cohort {w['jaar']} (n = {w['n']}); cohorten {w['van']}–{w['tot']} samen: "
        f"{pct(w['o3'])} (n = {nl(w['n3'])})"
    )


def pool_trend(pc_o: dict, kkol: str, nkol: str) -> dict | None:
    """De laatste POOL waarneembare cohorten tegen de POOL daarvoor."""
    j = laatste_obs(pc_o, nkol)
    if j is None:
        return None
    a = list(range(j - POOL + 1, j + 1))
    b = list(range(j - 2 * POOL + 1, j - POOL + 1))
    zicht = lambda jj: periode(y for y in jj if y in pc_o and pc_o[y].get(nkol) is not None)
    return {
        "j": j,
        "p1": zicht(a),
        "p0": zicht(b),
        "k1": som(pc_o, a, kkol),
        "n1": som(pc_o, a, nkol),
        "k0": som(pc_o, b, kkol),
        "n0": som(pc_o, b, nkol),
        "van": j - 2 * POOL + 1,
        "tot": j,
    }


# ---- regels -----------------------------------------------------------------------------------------------------
def vergelijk_regel(w, drempel: float, wat_kort: str, wat: str, vgl_kort: str) -> dict | None:
    """Wijkt de opleiding af van de vergelijkingsgroep (gepoold venster)?"""
    if w is None or w["n3"] < MIN_N_REGEL or w["nv3"] < MIN_N_REGEL:
        return None
    v = verschil(w["k3"], w["n3"], w["kv3"], w["nv3"])
    if abs(v["d"]) < drempel or not v["zeker"]:
        return None
    hoger = v["d"] > 0
    return {
        "ratio": abs(v["d"]) / drempel,
        "kort": f"{wat_kort} {'hoger' if hoger else 'lager'} dan {vgl_kort}",
        "kop": f"{wat} ligt {pp(v['d'])} {'hoger' if hoger else 'lager'} dan bij {vgl_kort}.",
        "tekst": (
            f"Cohorten {w['periode']}: {pct(w['o3'])} (n = {nl(w['n3'])}) tegen "
            f"{pct(w['v3'])} bij {vgl_kort} (n = {nl(w['nv3'])}). Verschil {nl(abs(v['d']))} "
            "procentpunt."
        ),
    }


def nieuw_regel(w, drempel: float, wat_kort: str, wat: str, vgl_kort: str) -> dict | None:
    """Wijkt het nieuwste cohort af van de vergelijkingsgroep? Alleen bij n >= MIN_N_REGEL aan beide kanten."""
    if w is None or is_na(w["nv"]) or w["n"] < MIN_N_REGEL or w["nv"] < MIN_N_REGEL:
        return None
    v = verschil(w["k"], w["n"], w["kv"], w["nv"])
    if abs(v["d"]) < drempel or not v["zeker"]:
        return None
    hoger = v["d"] > 0
    return {
        "ratio": abs(v["d"]) / drempel,
        "kort": f"{wat_kort} {w['jaar']} {'hoger' if hoger else 'lager'} dan {vgl_kort}",
        "kop": f"{wat} ligt in cohort {w['jaar']} {pp(v['d'])} {'hoger' if hoger else 'lager'} dan bij {vgl_kort}.",
        "tekst": (
            f"Cohort {w['jaar']}: {pct(w['o'])} (n = {nl(w['n'])}) tegen {pct(w['v'])} bij {vgl_kort} "
            f"(n = {nl(w['nv'])}). Verschil {nl(abs(v['d']))} procentpunt."
        ),
    }


def trend_regel(t, drempel: float, wat_kort: str, wat: str) -> dict | None:
    """Verandert de uitkomst ten opzichte van de POOL cohorten daarvoor?"""
    if t is None or t["n1"] < MIN_N_REGEL or t["n0"] < MIN_N_REGEL:
        return None
    v = verschil(t["k1"], t["n1"], t["k0"], t["n0"])
    if abs(v["d"]) < drempel or not v["zeker"]:
        return None
    stijgt = v["d"] > 0
    p0, p1 = 100 * t["k0"] / t["n0"], 100 * t["k1"] / t["n1"]
    return {
        "ratio": abs(v["d"]) / drempel,
        "kort": f"{wat_kort} {'stijgt' if stijgt else 'daalt'}",
        "kop": f"{wat} is {'gestegen' if stijgt else 'gedaald'} van {pct(p0)} naar {pct(p1)}.",
        "tekst": (
            f"Cohorten {t['p1']}: {pct(p1)} (n = {nl(t['n1'])}), tegen "
            f"{pct(p0)} in {t['p0']} (n = {nl(t['n0'])})."
        ),
    }


def regel(id_: str, gewicht: float, f: Callable[[], dict | None]) -> dict | None:
    """Voer een regel uit; een fout of None betekent dat de regel niet aanslaat."""
    try:
        r = f()
    except (ZeroDivisionError, KeyError, TypeError):
        return None
    if r is None:
        return None
    return {"id": id_, "soort": "regel", **r, "score": r["ratio"] * gewicht}


def instroom_regel(n_coh: Callable[[int], int], L: int) -> dict | None:
    """Verandert de instroom meer dan 20% ten opzichte van het gemiddelde van de 3 jaar ervoor?"""
    n1 = n_coh(L)
    n0 = sum(n_coh(j) for j in range(L - 3, L)) / 3
    if n1 < MIN_N_REGEL or n0 < MIN_N_REGEL or min(n_coh(j) for j in range(L - 3, L)) < MIN_N:
        return None
    ch = 100 * (n1 - n0) / n0
    if abs(ch) < 20:
        return None
    groeit = ch > 0
    return {
        "ratio": abs(ch) / 20,
        "kort": f"Instroom {'groeit' if groeit else 'krimpt'}",
        "kop": f"De instroom {'groeit' if groeit else 'krimpt'} naar {n1} studenten.",
        "tekst": (
            f"In {L} begonnen {n1} studenten, tegen gemiddeld {nl(n0)} in {L - 3}–{L - 1} "
            f"({'+' if groeit else '−'}{pct(abs(ch))})."
        ),
    }


def groepkloof_regel(groot: dict | None, pool_g5: list[int], master: bool = False) -> dict | None:
    """Het grootste verschil tussen groepen op de groepenpagina (drempel 10 procentpunt)."""
    if groot is None:
        return None
    g = groot["contrast"]
    if not g["zeker"] or abs(g["d"]) < 10 or min(g["na"], g["nb"]) < MIN_N_REGEL:
        return None
    meer = g["d"] > 0
    return {
        "ratio": abs(g["d"]) / 10,
        "kort": f"Verschil bij {groot['naam'].lower()}",
        "kop": f"Verschil in {'aandeel gestopt' if master else 'uitval'}: {g['label']} {pp(g['d'])}.",
        "tekst": (
            f"{g['label']}: {pp(g['d'])} {'meer' if meer else 'minder'} {'gestopt' if master else 'uitval'} "
            f"(n = {g['na']} en {g['nb']}, cohorten {periode(pool_g5)})."
        ),
    }


def context_regel(w, wat: str, vgl_kort: str) -> dict | None:
    """Context bij een uitkomst die geen regel werd: de cijfers op een rij."""
    if w is None:
        return None
    v = verschil(w["k3"], w["n3"], w["kv3"], w["nv3"])
    if is_na(v["d"]):
        oordeel = "Het verschil is niet te bepalen."
    elif v["zeker"]:
        oordeel = "Dat verschil is klein."
    else:
        oordeel = "Geen duidelijk verschil."
    return {
        "id": "ctx",
        "soort": "context",
        "kort": "Ter vergelijking",
        "tekst": (
            f"{wat}, cohorten {w['periode']}: {pct(w['o3'])} (n = {nl(w['n3'])}), bij "
            f"{vgl_kort} {pct(w['v3'])}. {oordeel}"
        ),
    }


@dataclass
class Vensters:
    """De vensters (laatste cohort plus gepoold) waar de pagina's en regels op steunen."""

    uit: dict | None
    sw: dict | None
    rend: dict | None
    rend_nom: dict | None
