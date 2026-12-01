"""Statistiek (Wilson-interval, verschil van proporties), vensters en de vaste regels voor "wat valt op".

Geen AI: een regel slaat alleen aan bij genoeg studenten (MIN_N_REGEL), een effect boven de drempel
en een 95%-betrouwbaarheidsinterval zonder nul. Score = effect / drempel * gewicht.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from .cohort import MIN_N
from .opmaak import is_na, nl, pct, pp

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
    klein = [n < MIN_N for _, n in d]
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


def onderdruk_blokken(
    groepen: list[tuple], blokken: list[set], overig: str = "overig"
) -> list[tuple]:
    """Als `onderdruk`, maar ook veilig als de som van een blok groepen elders in het factsheet staat.

    Voorbeeld: het rendement op de horizon is diploma eigen opleiding + diploma elders; staat dat
    percentage (met n) op een tegel, dan is binnen dat blok "blok min getoonde cellen" terug te
    rekenen, en daarbuiten "totaal min blok min getoonde cellen". `blokken` zijn disjuncte sets
    groepen; de groepen buiten alle blokken vormen samen nog een blok. Wordt in een blok iets
    getoond en is het verborgen deel van dat blok 1..MIN_N-1, dan gaat ook de kleinste getoonde
    cel van dat blok naar overig.
    """
    n_van = {g: int(n) for g, n in groepen if n is not None and n > 0}
    zicht = {g: n for g, n in n_van.items() if n >= MIN_N}
    in_blok = set().union(*blokken) if blokken else set()
    delen = [set(b) & set(n_van) for b in blokken] + [set(n_van) - in_blok]

    def verborgen(b) -> int:
        return sum(n_van[g] for g in b if g not in zicht)

    while zicht:
        # binnen een blok, en daarna voor overig als geheel (zoals `onderdruk`)
        lek = next((b for b in delen if any(g in zicht for g in b) and 0 < verborgen(b) < MIN_N), None)
        if lek is None and 0 < verborgen(n_van) < MIN_N:
            lek = set(zicht)
        if lek is None:
            break
        del zicht[min((g for g in zicht if g in lek), key=lambda g: zicht[g])]  # eerste kleinste
    rest = verborgen(n_van)
    if not zicht or sum(n_van.values()) < MIN_N:
        return []
    return list(zicht.items()) + ([(overig, rest)] if rest > 0 else [])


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
    kv3, nv3 = som(pc_v, jj, kkol), som(pc_v, jj, nkol)
    return {
        "jaar": j,
        "van": min(jj),
        "tot": j,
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
        "venster": f"{w['van']}–{w['tot']}",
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
    return {
        "j": j,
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
            f"Cohorten {w['van']}–{w['tot']}: {pct(w['o3'])} (n = {nl(w['n3'])}) tegen "
            f"{pct(w['v3'])} bij {vgl_kort} (n = {nl(w['nv3'])}). Verschil {nl(abs(v['d']))} "
            f"procentpunt, 95%-BI {nl(v['lo'])} tot {nl(v['hi'])}."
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
            f"(n = {nl(w['nv'])}). Verschil {nl(abs(v['d']))} procentpunt, 95%-BI {nl(v['lo'])} tot {nl(v['hi'])}."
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
            f"Cohorten {t['tot'] - POOL + 1}–{t['tot']}: {pct(p1)} (n = {nl(t['n1'])}), tegen "
            f"{pct(p0)} in {t['van']}–{t['tot'] - POOL} (n = {nl(t['n0'])}). "
            f"95%-BI van het verschil: {nl(v['lo'])} tot {nl(v['hi'])} procentpunt."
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
    if n1 < MIN_N_REGEL or n0 < MIN_N_REGEL:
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


def groepkloof_regel(groot: dict | None, pool_g5: list[int]) -> dict | None:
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
        "kop": f"Verschil in uitval: {g['label']} {pp(g['d'])}.",
        "tekst": (
            f"{g['label']}: {pp(g['d'])} {'meer' if meer else 'minder'} uitval (95%-BI "
            f"{nl(g['lo'])} tot {nl(g['hi'])}; n = {g['na']} en {g['nb']}, cohorten "
            f"{min(pool_g5)}–{max(pool_g5)})."
        ),
    }


def context_regel(w, wat: str, vgl_kort: str) -> dict | None:
    """Context bij een uitkomst die geen regel werd: de cijfers op een rij."""
    if w is None:
        return None
    v = verschil(w["k3"], w["n3"], w["kv3"], w["nv3"])
    if is_na(v["d"]):
        oordeel = "niet te bepalen"
    elif v["zeker"]:
        oordeel = "klein"  # (sic) zo staat het in bereken.R
    else:
        oordeel = "niet zeker"
    return {
        "id": "ctx",
        "soort": "context",
        "kort": "Ter vergelijking",
        "tekst": (
            f"{wat}, cohorten {w['van']}–{w['tot']}: {pct(w['o3'])} (n = {nl(w['n3'])}), bij "
            f"{vgl_kort} {pct(w['v3'])}. Dat verschil is {oordeel}."
        ),
    }


@dataclass
class Vensters:
    """De vensters (laatste cohort plus gepoold) waar de pagina's en regels op steunen."""

    uit: dict | None
    sw: dict | None
    rend: dict | None
    rend_nom: dict | None
