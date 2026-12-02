"""Het datamodel van de factsheet: per pagina de getallen, koppen en noten.

`bouw_factsheet()` geeft een gewone dict met dezelfde structuur als `D` in bereken.R; het template
(`factsheet.html`) tekent alleen. Het template bevat geen opleidingsspecifieke tekst.
Opbouw: kerncijfers en trend, instroom, eerste jaar, studiesucces, groepen, regels, bijlage.
"""

from __future__ import annotations

import bisect
import os
import statistics
from pathlib import Path

import polars as pl

from .cohort import (
    MIN_N,
    STATUSSEN,
    TYPE_LABEL,
    Instelling,
    Opleiding,
    per_cohort,
    verrijk_opleiding,
)
from .inlezen import meest_voorkomend
from .opmaak import is_na, nl, pct, periode, pp, zonder_prefix
from .regels import (
    GEWICHT,
    INDICATOR,
    MIN_N_REGEL,
    POOL,
    SPARK,
    context_regel,
    getoond_verdeling,
    groepkloof_regel,
    instroom_regel,
    kies_indeling,
    kies_index,
    laatste_obs,
    nieuw_export,
    nieuw_regel,
    nieuwste,
    onderdruk,
    p100,
    pool_trend,
    regel,
    som,
    trend_regel,
    vergelijk_regel,
    verschil,
    vgl_verdeling,
    wilson,
)
from .vooropleiding import ONBEKENDE_POSTCODES

# Provincie per postcodegebied: vanaf dit viercijferige postcodegetal (R: `pc_tegels`).
PC_TEGELS = [
    (1000, "Noord-Holland"), (1300, "Flevoland"), (1380, "Noord-Holland"), (1390, "Utrecht"),
    (1400, "Noord-Holland"), (2200, "Zuid-Holland"), (3400, "Utrecht"), (4000, "Gelderland"),
    (4200, "Zuid-Holland"), (4300, "Zeeland"), (4600, "Noord-Brabant"), (5300, "Gelderland"),
    (5400, "Noord-Brabant"), (5800, "Limburg"), (6500, "Gelderland"), (7400, "Overijssel"),
    (7700, "Drenthe"), (8000, "Overijssel"), (8200, "Flevoland"), (8400, "Friesland"),
    (9300, "Drenthe"), (9500, "Groningen"), (10000, None),
]  # fmt: skip
# Provincietegels voor de kaart: (provincie, afkorting, x, y).
TEGELS = [
    ("Groningen", "GR", 4, 1), ("Friesland", "FR", 3, 1), ("Noord-Holland", "NH", 2, 2),
    ("Flevoland", "FL", 3, 2), ("Drenthe", "DR", 4, 2), ("Zuid-Holland", "ZH", 2, 3),
    ("Utrecht", "UT", 3, 3), ("Overijssel", "OV", 4, 3), ("Zeeland", "ZE", 1, 4),
    ("Noord-Brabant", "NB", 2, 4), ("Gelderland", "GE", 3, 4), ("Limburg", "LI", 3, 5),
]  # fmt: skip

HERKOMST_VASTE_ORDE = [
    "andere bachelor van de instelling",
    "andere wo-instelling",
    "hbo",
    "buitenland",
    "overig of onbekend",
]
RE_EIGEN_OF_ANDERE_BACHELOR = "^eigen bachelor|andere bachelor van de instelling"


# ---- hulpfuncties -------------------------------------------------------------------------------------------------
def r_vector(waarden: list):
    """Een R-vector van lengte 1 wordt in JSON een scalar (auto_unbox), anders een lijst."""
    return waarden[0] if len(waarden) == 1 else list(waarden)


def tel(df: pl.DataFrame, expr: pl.Expr, volgorde: list[str] | None = None) -> list[tuple]:
    """Aantallen per groep, gesorteerd zoals R's `count()`: op waarde (C-volgorde), ontbrekend laatst.

    Met `volgorde` (factorniveaus) sorteren we op die volgorde.
    """
    rijen = df.select(expr.alias("g")).group_by("g").len().rows()
    if volgorde is not None:
        return sorted(rijen, key=lambda t: volgorde.index(t[0]))
    return sorted(rijen, key=lambda t: (t[0] is None, t[0] or ""))


def aandelen(delen: list[tuple]) -> list[dict]:
    """Rijen {groep, n, aandeel} met aandeel in procenten van het totaal van de rijen."""
    tot = sum(n for _, n in delen)
    return [{"groep": g, "n": n, "aandeel": 100 * n / tot} for g, n in delen]


def als_rijen(delen: list[tuple]) -> list[dict]:
    return [{"groep": g, "n": n} for g, n in delen]


def n_tekst(n: int) -> str:
    """"n = 12" in lopende tekst, maar nooit een aantal onder MIN_N."""
    return f"n = {nl(n)}" if n >= MIN_N else f"n < {MIN_N}"


def eerste_max(waarden: list) -> int | None:
    """Index van de eerste grootste waarde die niet ontbreekt (R: `which.max`)."""
    geldig = [(i, w) for i, w in enumerate(waarden) if not is_na(w)]
    if not geldig:
        return None
    return max(geldig, key=lambda t: (t[1], -t[0]))[0]


# Stand na 1 jaar in vier groepen (pagina 3): welke status (cohort.STATUSSEN) bij welke groep hoort.
NA1_ORDE = ["Nog in de opleiding", "Gewisseld", "Ander niveau of elders", "Gestopt"]
NA1_BLOKKEN = [{"Gestopt"}, {"Gewisseld"}]  # staan als eigen percentage op pagina 1 (uitval, switch)
NA1_GROEP = {
    "Nog bezig": "Nog in de opleiding",
    "Diploma eigen opleiding": "Nog in de opleiding",
    "Switch": "Gewisseld",
    "Uitval": "Gestopt",
}


def _indeling(*segmenten: tuple[str, list[str]]) -> list[tuple[str, set]]:
    return [(naam, set(groepen)) for naam, groepen in segmenten]


# Kleine groepen gaan niet naar "overig" maar samen met hun inhoudelijke buur (van fijn naar grof);
# `regels.kies_indeling` neemt de eerste indeling die privacyveilig is.
_N, _W, _A, _G = NA1_ORDE
NA1_INDELINGEN = [
    _indeling((_N, [_N]), (_W, [_W]), (_A, [_A]), (_G, [_G])),
    _indeling((_N, [_N]), ("Andere opleiding", [_W, _A]), (_G, [_G])),
    _indeling(("Studeert nog", [_N, _W, _A]), (_G, [_G])),
    _indeling((_N, [_N]), ("Niet meer in deze opleiding", [_W, _A, _G])),
]
_DE, _DEL, _NB, _SW, _AN, _U = STATUSSEN
STATUS_INDELINGEN = [
    _indeling(*[(s, [s]) for s in STATUSSEN]),
    _indeling((_DE, [_DE]), (_DEL, [_DEL]), (_NB, [_NB]), ("Andere opleiding", [_SW, _AN]), (_U, [_U])),
    _indeling((_DE, [_DE]), (_DEL, [_DEL]), ("Studeert nog", [_NB, _SW, _AN]), (_U, [_U])),
    _indeling(("Diploma", [_DE, _DEL]), (_NB, [_NB]), (_SW, [_SW]), (_AN, [_AN]), (_U, [_U])),
    _indeling(("Diploma", [_DE, _DEL]), (_NB, [_NB]), ("Andere opleiding", [_SW, _AN]), (_U, [_U])),
    _indeling(("Diploma", [_DE, _DEL]), ("Studeert nog", [_NB, _SW, _AN]), (_U, [_U])),
    _indeling((_DE, [_DE]), ("Geen diploma van deze opleiding", [_DEL, _NB, _SW, _AN, _U])),
    _indeling(("Diploma", [_DE, _DEL]), ("Nog geen diploma", [_NB, _SW, _AN, _U])),
    _indeling(("Diploma of studeert nog", [_DE, _DEL, _NB, _SW, _AN]), (_U, [_U])),
]


ONBEKEND = "onbekend"


def groep_indelingen(leeftijd_orde: list[str]) -> dict[str, tuple[list, tuple[set, set]]]:
    """Per kenmerk op de groepenpagina: indelingen van fijn naar grof en de twee kanten van de vaste vergelijking.

    Een kleine groep gaat samen met een verwante groep (havo en vwo, aangrenzende leeftijden, de rest met
    onbekend); `regels.kies_index` neemt de eerste indeling waarin geen som onder MIN_N af te leiden is uit
    het totaal. Alle indelingen houden de twee kanten van de vergelijking heel; past er geen, dan is er
    geen vergelijking.
    """
    o = ONBEKEND
    j1, j2, o1, o2 = leeftijd_orde
    rest_vo = ("overig of onbekend", ["ho", "buitenlands", "overig", o])
    return {
        "Vooropleiding": (
            [
                _indeling(*[(g, [g]) for g in ("havo", "vwo", "mbo", "ho", "buitenlands", "overig", o)]),
                _indeling(*[(g, [g]) for g in ("havo", "vwo", "mbo", "ho")], ("buitenlands, overig of onbekend", ["buitenlands", "overig", o])),
                _indeling(*[(g, [g]) for g in ("havo", "vwo", "mbo")], rest_vo),
                _indeling(("havo/vwo", ["havo", "vwo"]), ("mbo", ["mbo"]), ("ho", ["ho"]), ("buitenlands, overig of onbekend", ["buitenlands", "overig", o])),
                _indeling(("havo/vwo", ["havo", "vwo"]), ("mbo", ["mbo"]), rest_vo),
            ],
            ({"mbo"}, {"havo", "vwo"}),
        ),
        "Geslacht": ([_indeling(("vrouw", ["vrouw"]), ("man", ["man"]), (o, [o]))], ({"man"}, {"vrouw"})),
        "Leeftijd": (
            [
                _indeling(*[(g, [g]) for g in leeftijd_orde], (o, [o])),
                _indeling((f"{j2} of jonger", [j1, j2]), (o1, [o1]), (o2, [o2]), (o, [o])),
                _indeling((j1, [j1]), (j2, [j2]), (f"{o1} of ouder", [o1, o2]), (o, [o])),
                _indeling((f"{j2} of jonger", [j1, j2]), (f"{o1} of ouder", [o1, o2]), (o, [o])),
            ],
            ({o1, o2}, {j1, j2}),
        ),
        "Herkomst": (
            [_indeling(("Nederlands", ["Nederlands"]), ("internationaal", ["internationaal"]), (o, [o]))],
            ({"internationaal"}, {"Nederlands"}),
        ),
        "Ervaring in het ho": (
            [_indeling(("nieuw in het ho", ["nieuw in het ho"]), ("eerder in het ho", ["eerder in het ho"]), (o, [o]))],
            ({"eerder in het ho"}, {"nieuw in het ho"}),
        ),
        "Vorige opleiding": (
            [_indeling(("bachelor bij deze instelling", ["bachelor bij deze instelling"]), ("elders of onbekend", ["elders of onbekend", o]))],
            ({"elders of onbekend", o}, {"bachelor bij deze instelling"}),
        ),
    }


def herkomst_indelingen(eigen: list[str]) -> list[list[tuple[str, set]]]:
    """Indelingen voor de herkomst van masterstudenten, van fijn naar grof (zie `NA1_INDELINGEN`)."""
    ab, wo, hbo, bu, ov = HERKOMST_VASTE_ORDE
    inst = ("bachelor van deze instelling", [*eigen, ab])
    los_inst = [(e, [e]) for e in eigen] + [(ab, [ab])]
    bu_ov = ("buitenland, overig of onbekend", [bu, ov])
    return [
        _indeling(*los_inst, (wo, [wo]), (hbo, [hbo]), (bu, [bu]), (ov, [ov])),
        _indeling(*los_inst, (wo, [wo]), (hbo, [hbo]), bu_ov),
        _indeling(inst, (wo, [wo]), (hbo, [hbo]), (bu, [bu]), (ov, [ov])),
        _indeling(inst, (wo, [wo]), (hbo, [hbo]), bu_ov),
        _indeling(inst, ("andere instelling in Nederland", [wo, hbo]), bu_ov),
        _indeling(inst, ("elders of onbekend", [wo, hbo, bu, ov])),
    ]


def duur_verdeling(teller: dict[int, int], nom: int, top: int) -> list[dict]:
    """Studiejaren tot het diploma als verdeling (1..top; `top` = top jaar of langer), privacyveilig.

    Kleine jaren gaan samen met de aangrenzende jaren: vooraan "binnen a jaar", achteraan "c jaar of
    langer" (van fijn naar grof). Het aandeel binnen de nominale duur staat in de kop: dat is een bekende som.
    """
    naam = {j: f"{j} jaar" + (" of langer" if j == top else "") for j in range(1, top + 1)}
    kandidaten = []
    for a in range(1, top + 1):  # kop: jaren 1..a samen
        for c in range(a + 1, top + 2):  # staart: jaren c..top samen (c = top + 1: geen staart)
            segs = [("1 jaar" if a == 1 else f"binnen {a} jaar", set(range(1, a + 1)))]
            segs += [(naam[j], {j}) for j in range(a + 1, min(c, top + 1))]
            if c <= top:
                segs.append((naam[top] if c == top else f"{c} jaar of langer", set(range(c, top + 1))))
            kandidaten.append((-len(segs), a, [(nm, {str(j) for j in st}) for nm, st in segs], segs))
    kandidaten.sort(key=lambda t: (t[0], t[1]))
    o = kies_indeling([(str(j), n) for j, n in teller.items()], [k[2] for k in kandidaten], [{str(j) for j in range(1, nom + 1)}])
    if not o:
        return []
    hoogste = {nm: max(st) for k in kandidaten for nm, st in k[3]}
    return [{**q, "nominaal": hoogste[q["groep"]] <= nom} for q in aandelen(o)]


def per_lid(vgl: pl.DataFrame) -> list[pl.DataFrame]:
    """De vergelijkingsgroep per opleiding (code), voor sommen over wat elke opleiding zelf mag tonen."""
    return [vgl.filter(pl.col("code") == c) for c in sorted(set(vgl["code"].drop_nulls().to_list()))]


# tellers en noemers per cohort (cohort.per_cohort): de vergelijking telt per paar alleen opleidingen mee
# die in dat cohort zelf minstens MIN_N in de noemer hebben (anders zou de som een kleine groep verraden)
def _paren(rend_k: list[int], herinschr: bool) -> list[tuple[str, list[str]]]:
    """Noemer en tellers per indicator in `cohort.per_cohort`."""
    paren = [("n_u", ["k_u", "k_s"]), ("n_h", ["k_h"])] + [(f"n_r{k}", [f"k_r{k}"]) for k in rend_k]
    return paren + ([("n_rh", ["k_rh"])] if herinschr else [])


def zonder_kleine(pc: dict[int, dict], rend_k: list[int], herinschr: bool) -> dict[int, dict]:
    """Cohorten met minder dan MIN_N in de noemer tellen per indicator niet mee (teller en noemer None).

    Zo'n cohort staat nergens los (tabel, sparkline). Een som over cohorten (3 cohorten samen, gemiddelde
    ervoor, trend) zou het dan verraden: som min de zichtbare cohorten. Daarom tellen sommen alleen
    zichtbare cohorten.
    """
    pc = {j: dict(x) for j, x in pc.items()}
    for x in pc.values():
        for nk, kk in _paren(rend_k, herinschr):
            if x.get(nk) is not None and x[nk] < MIN_N:
                for kol in [nk, *kk]:
                    x[kol] = None
    return pc


def per_cohort_vgl(
    vgl: pl.DataFrame, jaren: list[int], L: int, rend_k: list[int], herinschr: bool, rend_kpi: int,
    pcs: list[dict] | None = None,
) -> dict[int, dict]:
    """Zoals `cohort.per_cohort`, maar als som over de andere opleidingen, elk alleen waar die zelf MIN_N haalt.

    Zo is elk getal van de vergelijkingsgroep een som van getallen die de andere opleidingen in hun eigen
    factsheet mogen tonen; uit de factsheets samen is dan geen kleine groep terug te rekenen.
    `pcs`: `per_cohort` per andere opleiding (in de volgorde van `per_lid`), als die er al is.
    """
    tot = per_cohort(vgl.head(0), jaren, L, rend_k, herinschr, rend_kpi)
    if pcs is None:
        pcs = [per_cohort(d, jaren, L, rend_k, herinschr, rend_kpi) for d in per_lid(vgl)]
    for pc in pcs:
        for j in jaren:
            if pc[j]["n"] >= MIN_N:
                tot[j]["n"] += pc[j]["n"]
            for nk, kk in _paren(rend_k, herinschr):
                n = pc[j].get(nk)
                if n is None or n < MIN_N:
                    continue
                for kol in [nk, *kk]:
                    tot[j][kol] = (tot[j][kol] or 0) + (pc[j][kol] or 0)
    return tot


# groepen in de samenstelling die ook als 0% een eigen rij krijgen (per type, zodat de hele vergelijkingsgroep
# dezelfde regel heeft); de andere groepen alleen vanaf MIN_N. Geen vermelding: alle groepen behalve onbekend.
SAM_VAST = {("Vooropleiding", "wo"): {"havo", "vwo"}, ("Vooropleiding", "hbo"): {"havo", "vwo", "mbo"}}


def sam_rijen(groepen: list[tuple], orde: list[str], vast: set | None = None) -> tuple[dict[str, int], int] | None:
    """Wat een opleiding zelf toont van een kenmerk in de samenstelling: per losse groep het aantal, en het totaal.

    Losse groepen: elke groep uit `orde` die apart staat (minstens MIN_N, `regels.onderdruk`), en de groepen uit
    `vast` (standaard heel `orde` behalve "onbekend") die leeg zijn (0%). De rest (kleine groepen, groepen buiten
    `orde`) staat samen als "overig" = totaal min de losse groepen. None: het kenmerk staat er niet.
    """
    ro = {g: int(n) for g, n in groepen if n}
    od = dict(onderdruk(list(ro.items())))
    if not od:
        return None
    vast = set(orde) - {ONBEKEND} if vast is None else vast
    rijen = {g: od.get(g, 0) for g in orde if g != "overig" and (g in od or (g not in ro and g in vast))}
    return rijen, sum(ro.values())


def vgl_samenstelling(rijen: list[str], leden: list[tuple[dict[str, int], int] | None]) -> dict[str, float | None]:
    """Samenstelling van de vergelijkingsgroep, rij voor rij: alleen over opleidingen die die rij zelf tonen.

    `rijen`: de losse groepen die deze opleiding toont; "overig" is de rest. `leden`: per andere opleiding
    `sam_rijen` (wat ze zelf toont, in haar eigen cohorten), of None. Per groep tellen teller en noemer alleen
    de opleidingen die die groep zelf apart (of als 0) tonen; voor "overig" de opleidingen die alle `rijen`
    tonen (dan is hun rest het totaal min die rijen). Zo is elk aandeel uit de andere factsheets na te rekenen:
    het voegt niets toe, ook niet in combinatie met andere factsheets. Een aandeel vanaf een noemer van MIN_N.
    """
    leden = [x for x in leden if x is not None]

    def aandeel(mee: list[tuple[int, int]]) -> float | None:
        noemer = sum(t for _, t in mee)
        return 100 * sum(k for k, _ in mee) / noemer if noemer >= MIN_N else None

    uit = {g: aandeel([(r[g], t) for r, t in leden if g in r]) for g in rijen}
    uit["overig"] = aandeel([(t - sum(r[g] for g in rijen), t) for r, t in leden if all(g in r for g in rijen)])
    return uit


def _na1_tel(d: pl.DataFrame, jaar: int) -> list[tuple]:
    x = d.filter(pl.col("jaar") == jaar, pl.col("obs1"))
    groep = pl.col("st1").replace_strict(NA1_GROEP, default="Ander niveau of elders")
    return tel(x, groep, NA1_ORDE)


def stand_na_1_jaar(d: pl.DataFrame, jaar: int) -> tuple[int, list[dict]]:
    """Totaal n (waarneembaar) en de privacyveilige verdeling (`NA1_INDELINGEN`) voor een cohort."""
    cnt = _na1_tel(d, jaar)
    o = kies_indeling(cnt, NA1_INDELINGEN, NA1_BLOKKEN)
    return sum(n for _, n in cnt), aandelen(o) if o else []


def stand_na_1_jaar_vgl(leden: list[pl.DataFrame], pcs: list[dict], jaar: int) -> tuple[int, list[dict], bool]:
    """De vergelijkingsgroep na 1 jaar: som over de andere opleidingen (`regels.vgl_verdeling`).

    Een andere opleiding telt mee als haar eigen factsheet dit cohort toont (haar nieuwste cohort na 1 jaar);
    uitval en switch van dat cohort staan dan op haar pagina 1."""
    rij = []
    for d, pc in zip(leden, pcs, strict=True):
        cnt = _na1_tel(d, jaar)
        sp = getoond_verdeling(cnt, NA1_INDELINGEN, NA1_BLOKKEN, NA1_BLOKKEN) if laatste_obs(pc, "n_u") == jaar else []
        rij.append((cnt, sp))
    return _vgl_stapel(rij, NA1_INDELINGEN)


def _vgl_stapel(leden: list[tuple[list[tuple], list[set]]], indelingen) -> tuple[int, list[dict], bool]:
    """n (meegetelde opleidingen), de verdeling van de vergelijkingsgroep en of er opleidingen buiten bleven."""
    o, n, n_alle = vgl_verdeling(leden, indelingen)
    return n, aandelen(o) if o else [], n < n_alle

VGL_STAPEL_NOOT = "De vergelijking telt alleen de opleidingen die deze groepen zelf tonen."


def oordeel_groep(v: dict | None, master: bool = False) -> str | None:
    """Het oordeel in woorden bij een vast contrast van twee groepen (pagina 4)."""
    if v is None or v["d"] is None:
        return None
    if not v["zeker"]:
        return "geen duidelijk verschil"
    return f"{pp(v['d'])} {'meer' if v['d'] > 0 else 'minder'} {'gestopt' if master else 'uitval'}"


# Namen van de segmenten in de stapelbalken (pagina 3) en wat ze betekenen; het template neemt de namen over
# (meta.stapel_namen), de noot onder een beeld legt alleen uit wat in dat beeld staat.
STAPEL_NAAM = {
    "Gewisseld": "Gewisseld van opleiding", "Ander niveau of elders": "Ander niveau",
    "Studeert nog": "Studeert nog (hier of elders)", "Diploma eigen opleiding": "Diploma deze opleiding",
    "Diploma elders (zelfde niveau)": "Diploma andere opleiding", "Diploma": "Diploma (deze of andere opleiding)",
    "Switch": "Gewisseld van opleiding", "Uitval": "Gestopt",
}  # fmt: skip
STAPEL_UITLEG = {
    "Nog in de opleiding": "ingeschreven in deze opleiding of al diploma",
    "Gewisseld": "naar een andere opleiding op hetzelfde niveau",
    "Ander niveau of elders": "ingeschreven op een ander niveau of diploma van een andere opleiding",
    "Andere opleiding": "in een andere opleiding, op hetzelfde of een ander niveau",
    "Studeert nog": "in deze opleiding (of al diploma) of in een andere opleiding",
    "Niet meer in deze opleiding": "gewisseld, ander niveau of gestopt",
    "Gestopt": "niet meer ingeschreven bij de instelling en geen diploma",
    "Diploma elders (zelfde niveau)": "diploma van een andere opleiding op hetzelfde niveau bij de instelling",
    "Diploma": "diploma van deze of een andere opleiding op hetzelfde niveau bij de instelling",
    "Nog bezig": "nog ingeschreven in deze opleiding",
    "Switch": "ingeschreven in een andere opleiding op hetzelfde niveau",
    "Ander niveau": "ingeschreven op een ander niveau",
    "Uitval": "niet meer ingeschreven bij de instelling en geen diploma",
    "Geen diploma van deze opleiding": "nog bezig, in een andere opleiding of gestopt",
    "Nog geen diploma": "nog ingeschreven of gestopt, zonder diploma",
    "Diploma of studeert nog": "diploma of nog ingeschreven",
}


def stapel_noot(fijn: list[str], *verdelingen: list[dict]) -> str:
    """Uitleg bij precies de segmenten die in het beeld staan, en of er groepen samengevoegd zijn."""
    groepen = list(dict.fromkeys(q["groep"] for v in verdelingen for q in v))
    uitleg = [f"{STAPEL_NAAM.get(g, g)} = {STAPEL_UITLEG[g]}." for g in groepen if g in STAPEL_UITLEG]
    samen = any(g not in fijn for g in groepen)
    return " ".join(uitleg) + (f" Groepen onder {MIN_N} staan samen met een verwante groep." if samen else "")


def na_1_jaar_kop(jaar: int, delen: list[dict]) -> str:
    aand = {q["groep"]: q["aandeel"] for q in delen}
    if "Nog in de opleiding" in aand:
        kop = f"Na 1 jaar zit {pct(aand['Nog in de opleiding'])} van cohort {jaar} nog in de opleiding"
    elif "Studeert nog" in aand:
        kop = f"Na 1 jaar studeert {pct(aand['Studeert nog'])} van cohort {jaar} nog (hier of in een andere opleiding)"
    elif delen:
        return f"Waar staat cohort {jaar} na 1 jaar?"
    else:
        return f"Cohort {jaar} na 1 jaar: de groepen zijn te klein om de verdeling te tonen"
    if "Gestopt" in aand:
        kop += f" en is {pct(aand['Gestopt'])} gestopt"
    return kop


def bouw_na_1_jaar(coh: pl.DataFrame, leden: list[pl.DataFrame], pcs: list[dict], w_uit: dict | None, vgl_kort: str) -> dict:
    """Stapelbalk-gegevens na 1 jaar: nieuwste waarneembare cohort, opleiding tegen vergelijkingsgroep."""
    if w_uit is None:
        return {"jaar": None, "kop": "Stand na 1 jaar nog niet waarneembaar", "n": None, "delen": [],
                "nv": None, "vdelen": [], "noot": "Nog geen cohort waarvan je de stand na 1 jaar kunt zien."}  # fmt: skip
    j = w_uit["jaar"]
    n, delen = stand_na_1_jaar(coh, j)
    nv, vdelen, deels = stand_na_1_jaar_vgl(leden, pcs, j)
    ok = nv >= MIN_N and vdelen
    return {
        "jaar": j,
        "kop": na_1_jaar_kop(j, delen),
        "n": n,
        "delen": delen,
        "nv": nv if ok else None,
        "vdelen": vdelen if ok else [],
        "noot": (
            f"Stand op 1 oktober van jaar 2, cohort {j}, tegen {vgl_kort} in hetzelfde cohort. "
            + stapel_noot(NA1_ORDE, delen, vdelen if ok else [])
            + (" " + VGL_STAPEL_NOOT if ok and deels else "")
        ),
    }


DOORSTROOM_TYPES = ("wo_ba", "ad")


# ---- hoofdfunctie ---------------------------------------------------------------------------------------------------
def bouw_factsheet(
    inst: Instelling, opl: Opleiding, assets: str | None = None, logo: str | None = None
) -> dict:
    """Bereken alles voor een opleiding en geef het datamodel (dict) voor het template.

    `logo` is een data-URI van het instellingslogo (zie `logo.logo_data_uri`); zonder logo staat de
    sleutel `meta.logo` er niet."""
    if opl.coh.height == 0:
        raise ValueError(f"Geen eerstejaars-cohort voor {opl.naam} ({opl.vorm})")
    verrijk_opleiding(inst, opl)
    L = inst.L
    coh, vgl = opl.coh, opl.vgl
    is_master = opl.is_master
    nom, horizon = opl.nom, opl.horizon
    rend_k, rend_kpi, herinschr = opl.rend_k, opl.rend_kpi, opl.herinschr
    vgl_kort, vgl_lang = opl.vgl_kort, opl.vgl_lang
    naam = opl.naam

    JAREN = list(range(L - 11, L + 1))
    pc_o = zonder_kleine(per_cohort(coh, JAREN, L, rend_k, herinschr, rend_kpi), rend_k, herinschr)
    leden = per_lid(vgl)  # de andere opleidingen, elk zoals in haar eigen factsheet
    pc_leden = [per_cohort(d, JAREN, L, rend_k, herinschr, rend_kpi) for d in leden]
    pc_v = per_cohort_vgl(vgl, JAREN, L, rend_k, herinschr, rend_kpi, pc_leden)

    def n_coh(j: int) -> int:
        return pc_o[j]["n"] if j in pc_o else 0

    print(  # voortgang naar de console, zoals `message()` in bereken.R
        f"{naam} | code {opl.code} | type {opl.type} | vorm {opl.vorm} | cohort {L}: "
        f"{sum(1 for j in coh['jaar'] if j == L)}"
    )

    # ---- vensters en labels ---------------------------------------------------------------------------------
    uitval_label = (
        f"Gestopt zonder diploma binnen {horizon} jaar" if is_master else "Uitval na 1 jaar"
    )
    rend_label = (
        f"Diploma binnen {rend_kpi} jaar (herinschrijvers)"
        if herinschr
        else f"Diploma binnen {rend_kpi} jaar"
    )
    u_k, u_n = ("k_h", "n_h") if is_master else ("k_u", "n_u")
    r_k, r_n = ("k_rh", "n_rh") if herinschr else (f"k_r{rend_kpi}", f"n_r{rend_kpi}")

    W_UIT = nieuwste(pc_o, pc_v, u_k, u_n)
    W_SW = None if is_master else nieuwste(pc_o, pc_v, "k_s", "n_u")
    W_REND = nieuwste(pc_o, pc_v, r_k, r_n)
    W_REND_NOM = nieuwste(pc_o, pc_v, f"k_r{nom}", f"n_r{nom}") if is_master else None

    # ---- cover: kerncijfers -----------------------------------------------------------------------------------
    def kc(id_: str, label: str, w: dict | None) -> dict:
        if w is None:
            return {"id": id_, "label": label, "leeg": True, "sub": "nog niet waarneembaar"}
        return {
            "id": id_,
            "label": label,
            "sub": f"cohort {w['jaar']} · n = {w['n']}",
            "waarde": pct(w["o"]),
            **nieuw_export(w),
        }

    inst_n = [n_coh(j) for j in JAREN]
    instroom_kc = {
        "id": "instroom",
        "label": "Instroom",
        "sub": f"eerstejaars opleiding {L}",
        "waarde": nl(n_coh(L)),
        "jaar": L,
        "gem3": sum(n_coh(j) for j in range(L - 3, L)) / 3,
        "spark": [{"jaar": j, "n": n} for j, n in zip(JAREN[-SPARK:], inst_n[-SPARK:], strict=True)],
    }
    if is_master:
        kerncijfers = [
            instroom_kc,
            kc("rend_nom", f"Diploma binnen {nom} jaar", W_REND_NOM),
            kc("rend", rend_label, W_REND),
            kc("uitval", uitval_label, W_UIT),
        ]
    else:
        kerncijfers = [
            instroom_kc,
            kc("uitval", uitval_label, W_UIT),
            kc("rend", rend_label, W_REND),
            kc("switch", "Switch binnen 1 jaar", W_SW),
        ]

    # ---- instroom ---------------------------------------------------------------------------------------------------
    if is_master:
        coh = herkomst_master(inst, opl, coh)
    vol = coh.filter(pl.col("jaar").is_in(JAREN))
    eigen_bachelor = list(
        dict.fromkeys(
            h for h in vol["herkomst"].to_list() if h is not None and h.startswith("eigen bachelor")
        )
        if is_master
        else []
    )
    # som van deze groepen staat als "bachelor bij deze instelling" in de samenstelling (en de kop)
    BLOK_BACHELOR = set(eigen_bachelor) | {"andere bachelor van de instelling"}
    HK_INDELINGEN = herkomst_indelingen(eigen_bachelor)
    if is_master:
        volume = []
        for j in JAREN:
            x = vol.filter(pl.col("jaar") == j)
            o = kies_indeling(tel(x, pl.col("herkomst")), HK_INDELINGEN, [BLOK_BACHELOR])
            volume.append({"jaar": j, "n": x.height, "delen": als_rijen(o)})
        # alle namen die een segment kan krijgen, in vaste volgorde
        herk_lv = r_vector(list(dict.fromkeys(naam for ind in HK_INDELINGEN for naam, _ in ind)))
    else:
        volume = [
            {"jaar": j, "n": vol.filter(pl.col("jaar") == j).height, "delen": []} for j in JAREN
        ]
        herk_lv = []

    def leeftijden_van(d: pl.DataFrame) -> list[int]:
        return [
            x
            for j, x in zip(d["jaar"], d["leeftijd"], strict=True)
            if j in range(L - 4, L + 1) and x is not None
        ]

    # mediane leeftijd van de vergelijkingsgroep; bereken.R faalt als die leeg is, wij vallen terug
    # op de eigen opleiding (afwijking van R, alleen in dat randgeval)
    leeftijden = leeftijden_van(vgl) or leeftijden_van(coh)
    med_leeftijd = round(statistics.median(leeftijden))

    def kenmerken(m: int) -> list[tuple[str, pl.Expr, list[str]]]:
        """De kenmerken (naam, expressie, volgorde) bij mediane leeftijd m van de vergelijkingsgroep."""
        a = pl.col("leeftijd")
        klasse = (
            pl.when(a.is_null())
            .then(None)
            .when(a <= m - 0.5)
            .then(pl.lit(f"{m - 1} of jonger"))
            .when(a <= m + 0.5)
            .then(pl.lit(str(m)))
            .when(a <= m + 1.5)
            .then(pl.lit(str(m + 1)))
            .otherwise(pl.lit(f"{m + 2} of ouder"))
        )
        uit = []
        if not is_master:
            uit.append(("Vooropleiding", pl.col("voorop"),
                        ["havo", "vwo", "mbo", "ho", "buitenlands", "overig", "onbekend"]))  # fmt: skip
        uit.append(("Geslacht", pl.col("geslacht"), ["vrouw", "man"]))
        uit.append(("Leeftijd", klasse, [f"{m - 1} of jonger", str(m), str(m + 1), f"{m + 2} of ouder"]))
        uit.append(("Herkomst", pl.col("int_lab"), ["Nederlands", "internationaal"]))
        if not is_master:
            uit.append(("Ervaring in het ho", pl.col("nieuw_ho"),
                        ["nieuw in het ho", "eerder in het ho", "onbekend"]))  # fmt: skip
        if is_master:
            uit.append((
                "Vorige opleiding",
                pl.when(pl.col("herkomst").str.contains(RE_EIGEN_OF_ANDERE_BACHELOR))
                .then(pl.lit("bachelor bij deze instelling"))
                .otherwise(pl.lit("elders of onbekend")),
                ["bachelor bij deze instelling", "elders of onbekend"],
            ))  # fmt: skip
        return uit

    dims = kenmerken(med_leeftijd)
    leeftijd_orde = next(o for n, _, o in dims if n == "Leeftijd")

    P_NU = list(range(L - 4, L + 1))  # woonplaats: 5 cohorten samen, anders is elke provincie te klein

    def s_jaren(n_van) -> list[int]:
        """Cohorten van de samenstelling: het nieuwste, of bij minder dan MIN_N_REGEL de laatste POOL samen
        (cohorten onder MIN_N tellen niet mee in een som, zie zonder_kleine)."""
        if n_van(L) >= MIN_N_REGEL:
            return [L]
        return [j for j in range(L - POOL + 1, L + 1) if n_van(j) >= MIN_N]

    # samenstelling: nieuwste cohort tegen de vergelijkingsgroep in een beeld; is het nieuwste cohort
    # kleiner dan MIN_N_REGEL, dan de laatste POOL cohorten samen (het label zegt welke)
    n_nieuw = n_coh(L)
    S_JAREN = s_jaren(n_coh)
    S_LABEL = f"cohort {periode(S_JAREN)}" if len(S_JAREN) <= 1 else f"cohorten {periode(S_JAREN)} samen"
    vgl_s = herkomst_master(inst, opl, vgl) if is_master else vgl
    xo = coh.filter(pl.col("jaar").is_in(S_JAREN))
    # de andere opleidingen zoals in hun eigen factsheet: eigen cohorten en eigen leeftijdsklassen (hun
    # vergelijkingsgroep is de hele groep zonder henzelf)
    lft = pl.concat([d.select("code", "jaar", "leeftijd") for d in (coh, vgl)]).filter(
        pl.col("jaar").is_in(P_NU), pl.col("leeftijd").is_not_null()
    )
    sam_leden = []
    for d in per_lid(vgl_s):
        jj = s_jaren(lambda j, d=d: d.filter(pl.col("jaar") == j).height)
        m = lft.filter(pl.col("code") != d["code"][0])["leeftijd"].to_list() or leeftijden_van(d)
        sam_leden.append((d.filter(pl.col("jaar").is_in(jj)), kenmerken(round(statistics.median(m)) if m else med_leeftijd)))
    sam_dims = []
    for i_dim, (dnaam, f, orde) in enumerate(dims):
        if dnaam == "Ervaring in het ho":  # alleen op de groepenpagina
            continue
        vast = SAM_VAST.get((dnaam, "wo" if opl.type.startswith("wo") else "hbo"))
        eigen = sam_rijen(tel(xo, f), orde, vast)
        if eigen is None:  # de eigen verdeling is niet te tonen: dan ook dit kenmerk niet
            continue
        rijen, to = eigen
        v = vgl_samenstelling(
            list(rijen),
            [sam_rijen(tel(dx, km[i_dim][1]), km[i_dim][2], vast) for dx, km in sam_leden],
        )
        rest = to - sum(rijen.values())
        rij = [{"groep": g, "o": 100 * n / to, "v": v[g]} for g, n in rijen.items()]
        if rest or (v["overig"] is not None and v["overig"] >= 0.5):
            rij.append({"groep": "overig", "o": 100 * rest / to, "v": v["overig"]})
        sam_dims.append({"naam": dnaam, "groepen": rij})
    verschillen = [
        (g["o"] - g["v"], d["naam"], g)
        for d in sam_dims
        for g in d["groepen"]
        if g["o"] is not None and g["v"] is not None and g["groep"] != "overig"
    ]
    verschillen.sort(key=lambda t_: -abs(t_[0]))

    def groei(n1: int, ns: list[int]) -> float | None:
        """Verandering van n1 tegen het gemiddelde van ns, in procenten."""
        return 100 * (n1 / (sum(ns) / len(ns)) - 1) if sum(ns) else None

    voor_o = [n_coh(j) for j in range(L - 3, L)]
    voor_v = [pc_v[j]["n"] for j in range(L - 3, L)]
    gem3 = sum(voor_o) / 3 if min(voor_o) >= MIN_N else None  # een klein cohort zou uit het gemiddelde volgen
    d_o = groei(n_nieuw, voor_o) if gem3 is not None else None
    d_v = groei(pc_v[L]["n"], voor_v) if sum(voor_v) >= MIN_N else None

    pcx = [
        None if (p is None or p in ONBEKENDE_POSTCODES or p < 1000) else p
        for j, p in zip(coh["jaar"], coh["pc4"], strict=True)
        if j in P_NU
    ]
    vans = [v for v, _ in PC_TEGELS]
    provs = [bisect.bisect_right(vans, p) for p in pcx if p is not None]
    prov_tel: dict[str, int] = {}
    for i in provs:
        pv = PC_TEGELS[i - 1][1] if i > 0 else None
        if pv is not None:
            prov_tel[pv] = prov_tel.get(pv, 0) + 1
    n_nl = sum(prov_tel.values())
    herk = []
    for pv, afk, x_, y_ in TEGELS:
        n = prov_tel.get(pv, 0)
        herk.append(
            {
                "prov": pv,
                "afk": afk,
                "x": x_,
                "y": y_,
                "n": n,
                "aandeel": 100 * n / n_nl if n_nl else 0,
                "zichtbaar": n >= MIN_N,
            }
        )
    # complement: is er precies een verborgen provincie met studenten, dan is die af te leiden uit n_nl
    n_verborgen = sum(1 for h in herk if h["n"] > 0 and not h["zichtbaar"])
    top_p = sorted((h for h in herk if h["zichtbaar"]), key=lambda h: -h["n"])

    if is_master:
        xnu = coh.filter(pl.col("jaar") == L)["herkomst"].to_list()  # hetzelfde cohort als het beeld
        e = (
            sum(
                1
                for h in xnu
                if h is not None
                and (h.startswith("eigen bachelor") or h == "andere bachelor van de instelling")
            )
            / len(xnu)
            if xnu
            else None
        )
        volume_kop = (
            f"{pct(100 * e)} van de eerstejaars in {L} deed de bachelor bij deze instelling"
            if e is not None and len(xnu) >= MIN_N
            else f"Instroom in {L}"
        )
    else:
        volume_kop = f"Instroom in {L}"

    def teken(x: float) -> str:
        return "+" if x >= 0 else "−"

    if xo.height < MIN_N_REGEL:
        samenstelling_kop = "Te weinig eerstejaars om de samenstelling betrouwbaar te vergelijken"
    elif verschillen and abs(verschillen[0][0]) >= 10:
        _, dim, g0 = verschillen[0]
        samenstelling_kop = (
            f"Aandeel {g0['groep']} ({dim.lower()}) is {pct(g0['o'])} in {S_LABEL}, "
            f"tegen {pct(g0['v'])} bij {vgl_kort}"
        )
    else:
        samenstelling_kop = f"De samenstelling van {S_LABEL} lijkt op die van {vgl_kort}"

    if top_p and top_p[0]["aandeel"] >= 50:
        herkomst_kop = f"{pct(top_p[0]['aandeel'])} woont in {top_p[0]['prov']}"
    elif top_p:
        herkomst_kop = f"De meeste studenten wonen in {top_p[0]['prov']}"
    else:
        herkomst_kop = "Te weinig studenten per provincie"

    andere_vormen = [f"{v} {n}" for v, n in opl.vormen if v != opl.vorm]
    herkomst_nieuw = []
    if is_master and n_nieuw >= MIN_N:
        o_h = kies_indeling(tel(coh.filter(pl.col("jaar") == L), pl.col("herkomst")), HK_INDELINGEN, [BLOK_BACHELOR])
        herkomst_nieuw = aandelen(o_h) if o_h else []
    pag_instroom = {
        "kop": (
            f"Minder dan {MIN_N} eerstejaars in {L}"
            if n_nieuw < MIN_N
            else f"{nl(n_nieuw)} eerstejaars in {L}"
            + (
                f": {teken(d_o)}{pct(abs(d_o))} t.o.v. gemiddeld {nl(gem3)} in de drie jaar ervoor"
                if d_o is not None
                else ""
            )
            + (f"; bij {vgl_kort} {teken(d_v)}{pct(abs(d_v))}" if d_v is not None else "")
        ),
        "nieuw": {
            "jaar": L,
            "n": n_nieuw if n_nieuw >= MIN_N else None,
            "gem3": gem3,
            "d": d_o,
            "d_vgl": d_v,
            "spark": [
                {"jaar": j, "n": n_coh(j) if n_coh(j) >= MIN_N else None} for j in JAREN[-SPARK:]
            ],
            "herkomst": herkomst_nieuw,
        },
        "volume": volume,
        "herkomst_lv": herk_lv,
        "master": is_master,
        "volume_kop": volume_kop,
        "samenstelling": {
            "label": S_LABEL,
            "n": xo.height if xo.height >= MIN_N else None,  # bij terugval: de cohorten samen
            "dims": sam_dims,
        },
        "samenstelling_kop": samenstelling_kop,
        "tegels": herk,
        "herkomst_kop": herkomst_kop,
        "noot_volume": (
            f"Eerstejaars van de opleiding (hoofdinschrijving, {opl.vorm}, geen schakelprogramma). "
            + (
                f"Herkomst: bachelordiploma van de instelling uit de inschrijvingen; anders de hoogste vooropleiding binnen het ho. Groepen onder {MIN_N} staan samen met een verwante groep. "
                if is_master
                else ""
            )
            + (
                f"Andere vormen (alle cohorten): {', '.join(andere_vormen)}; die tellen hier niet mee."
                if len(opl.vormen) > 1
                else f"Alle eerstejaars zijn {opl.vorm}."
            )
        ),
        "noot_samenstelling": (
            f"{S_LABEL[0].upper()}{S_LABEL[1:]} tegen {vgl_kort}; aandeel van de eerstejaars per groep. "
            f"Groepen onder {MIN_N} vallen onder overig. De vergelijking telt per groep alleen de opleidingen die "
            "die groep zelf apart tonen."
            + (" – = te weinig studenten." if any(g["v"] is None for d in sam_dims for g in d["groepen"]) else "")
        ),
        "noot_herkomst": (
            f"Woonplaats van eerstejaars {min(P_NU)}–{L} met een Nederlandse postcode"
            + ("" if n_verborgen == 1 else f" ({n_tekst(n_nl)})")
            + ". Provincie benaderd uit de postcode."
        ),
    }

    # ---- eerste jaar (alleen Ad en bachelor): waar staat het nieuwste cohort na 1 jaar? -------------------------
    if not is_master:
        pag_eerste = bouw_na_1_jaar(coh, leden, pc_leden, W_UIT, vgl_kort)
    else:
        pag_eerste = None

    # ---- studiesucces -----------------------------------------------------------------------------------------------
    st_c = sorted(set(coh.filter(pl.col("obsh"))["jaar"].to_list()))[-10:]
    # sommen die elders staan: diploma eigen + elders = rendement op de horizon (tegel, bijlage);
    # bij een master is uitval op de horizon de tegel "gestopt zonder diploma"
    BLOK_STATUS = [{STATUSSEN[0], STATUSSEN[1]}] + ([{STATUSSEN[5]}] if is_master else [])

    def status_tel(d: pl.DataFrame, j: int) -> list[tuple]:
        return tel(d.filter(pl.col("jaar") == j, pl.col("obsh")), pl.col("sth"), STATUSSEN)

    def status_van(d: pl.DataFrame, j: int) -> tuple[int, list[dict]]:
        """Totaal n en de verdeling (onderdrukt) van de status op nominaal + 1 voor een cohort."""
        cnt = status_tel(d, j)
        o = kies_indeling(cnt, STATUS_INDELINGEN, BLOK_STATUS)
        return sum(n for _, n in cnt), aandelen(o) if o else []

    # nieuwste cohort met minstens MIN_N waarneembare studenten, opleiding en vergelijking naast elkaar
    st_ok = [j for j in st_c if status_van(coh, j)[0] >= MIN_N]
    status_nieuw = None
    if st_ok:
        jn = st_ok[-1]
        n_so, d_so = status_van(coh, jn)
        # een andere opleiding telt mee als haar factsheet dit cohort toont; het rendement op de horizon (en bij
        # een master gestopt) staat dan op haar eigen pagina's als het om hetzelfde cohort gaat
        vgl_st = []
        for d, pc in zip(leden, pc_leden, strict=True):
            cnt, sp = status_tel(d, jn), []
            if laatste_obs(pc, "n_h") == jn:
                gepubl = [BLOK_STATUS[0]] if laatste_obs(pc, f"n_r{horizon}") == jn else []
                sp = getoond_verdeling(cnt, STATUS_INDELINGEN, BLOK_STATUS, gepubl + BLOK_STATUS[1:])
            vgl_st.append((cnt, sp))
        n_sv, d_sv, st_deels = _vgl_stapel(vgl_st, STATUS_INDELINGEN)
        st_ok_v = n_sv >= MIN_N and d_sv
        status_nieuw = {
            "jaar": jn,
            "n": n_so,
            "delen": d_so,
            "nv": n_sv if st_ok_v else None,
            "vdelen": d_sv if st_ok_v else [],
            "deels": bool(st_ok_v and st_deels),
        }
    st_deels = status_nieuw.pop("deels") if status_nieuw else False
    # rendement per venster (k jaar): nieuwste waarneembare cohort per k, met sparkline
    rend_nieuw = []
    for k in rend_k:
        w = nieuwste(pc_o, pc_v, f"k_r{k}", f"n_r{k}")
        rend_nieuw.append({"k": k, **(nieuw_export(w) or {}), "leeg": w is None})
    duur_c = list(range(L - nom - 2 - 4, L - nom - 2 + 1))
    duur_df = (
        coh.filter(pl.col("jaar").is_in(duur_c), pl.col("dj_eigen").is_not_null())
        .with_columns((pl.col("dj_eigen") - pl.col("jaar") + 1).alias("jr"))
        .filter(pl.col("jr") >= 1)
    )
    top_jr = nom + 2
    teller = {}
    for jr in duur_df["jr"].to_list():
        teller[min(jr, top_jr)] = teller.get(min(jr, top_jr), 0) + 1
    duur_t = duur_verdeling(teller, nom, top_jr)
    binnen_nom = (
        100 * (duur_df.filter(pl.col("jr") <= nom).height / duur_df.height)
        if duur_df.height
        else None
    )

    # doorstroom na het diploma bij de instelling: wo-bachelor naar een master, Ad naar een hbo-bachelor. Niet bij
    # een hbo-bachelor: een hogeschool heeft weinig masters en de stap naar een wo-master valt buiten de instelling
    # (en buiten haar 1CHO); daar staat de studieduur van de afgestudeerden.
    door = bouw_doorstroom(inst, opl, coh, vgl) if opl.type in DOORSTROOM_TYPES else None

    rk = next((r for r in rend_nieuw if r["k"] == rend_kpi and not r["leeg"] and r["o"] is not None), None)
    rk = rk or next((r for r in rend_nieuw if not r["leeg"] and r["o"] is not None), None)
    if rk is None:
        rend_kop = "Rendement nog niet waarneembaar"
    else:
        rend_kop = f"Binnen {rk['k']} jaar haalt {pct(rk['o'])} van cohort {rk['jaar']} een diploma" + (
            f", tegen {pct(rk['v'])} bij {vgl_kort}" if rk["v"] is not None else ""
        )
    if status_nieuw is None:
        status_kop = "Studiesucces nog niet waarneembaar"
    else:
        eigen = {q["groep"]: q["aandeel"] for q in status_nieuw["delen"]}
        vgl_a = {q["groep"]: q["aandeel"] for q in status_nieuw["vdelen"]}
        kop0 = f"Cohort {status_nieuw['jaar']}, {horizon} jaar na instroom: "
        dip = next((g for g in ("Diploma eigen opleiding", "Diploma") if g in eigen), None)
        if dip is not None:
            wat = "een diploma van deze opleiding" if dip == "Diploma eigen opleiding" else "een diploma (deze of andere opleiding)"
            status_kop = kop0 + f"{pct(eigen[dip])} heeft {wat}" + (f"; {pct(vgl_a[dip])} bij {vgl_kort}" if dip in vgl_a else "")
        elif "Uitval" in eigen:
            status_kop = kop0 + f"{pct(eigen['Uitval'])} is gestopt zonder diploma"
        elif eigen:
            status_kop = f"Waar staat cohort {status_nieuw['jaar']} na {horizon} jaar?"
        else:
            status_kop = kop0 + "de groepen zijn te klein om de verdeling te tonen"
    uitval_kop = (
        f"{uitval_label} nog niet waarneembaar"
        if W_UIT is None
        else f"{pct(W_UIT['o'])} van cohort {W_UIT['jaar']} stopt zonder diploma binnen {horizon} jaar"
    )
    pag_succes = {
        "kop": status_kop,
        "horizon": horizon,
        "statussen": list(STATUSSEN),
        "status_nieuw": status_nieuw,
        "rend": rend_nieuw,
        "rend_kop": rend_kop,
        "uitval_kop": uitval_kop,
        "duur": duur_t,
        "duur_kop": (
            "Te weinig afgestudeerden voor de studieduur"
            if duur_df.height < MIN_N
            else f"{pct(binnen_nom)} van de afgestudeerden haalt het diploma binnen {nom} jaar"
        ),
        "duur_leeg": (
            None
            if len(duur_t) >= 2
            else f"Minder dan {MIN_N} afgestudeerden in de waarneembare cohorten."
            if duur_df.height < MIN_N
            else f"De studiejaren zijn per jaar te klein om als verdeling te tonen (minder dan {MIN_N})."
        ),
        "nominaal": nom,
        "door": door,
        "noot_status": (
            f"Nominaal + 1 = {horizon} jaar na instroom, nieuwste cohort met minstens {MIN_N} waarneembare studenten; "
            "elke student telt één keer. "
            + (stapel_noot(STATUSSEN, status_nieuw["delen"], status_nieuw["vdelen"]) if status_nieuw else "")
            + (" " + VGL_STAPEL_NOOT if st_deels else "")
        ),
        "noot_rend": (
            f"Diploma van de instelling op hetzelfde niveau binnen {', '.join(str(k) for k in rend_k[:-1])} of {rend_k[-1]} jaar, alle eerstejaars. "
            "Per venster het nieuwste cohort dat al waarneembaar is, daarom verschilt het cohortjaar."
            + (
                f" Pagina 1 toont het diploma binnen {rend_kpi} jaar van herinschrijvers (wie na 1 jaar nog in de opleiding zit): een andere groep."
                if herinschr
                else ""
            )
        ),
        "noot_duur": (
            f"Van de afgestudeerden in de eigen opleiding uit cohorten {min(duur_c)}–{max(duur_c)} ({n_tekst(duur_df.height)}): "
            f"studiejaren tot het diploma. {opl.nom_noot}"
        ),
    }

    # ---- groepen: kenmerken en kansengelijkheid (gepoold, met 95%-BI) -----------------------------------------
    POOL_G5 = (
        [j for j in range(W_UIT["tot"] - 4, W_UIT["tot"] + 1) if pc_o.get(j, {}).get(u_n) is not None]
        if W_UIT is not None
        else []
    )
    gx = coh.filter(
        pl.col("jaar").is_in(POOL_G5), pl.col("obsh") if is_master else pl.col("obs1")
    ).with_columns(((pl.col("sth") == "Uitval") if is_master else pl.col("uitval1")).alias("uit"))
    gem_g = 100 * gx["uit"].mean() if gx.height else None
    LABELS = {
        "Vorige opleiding": "elders tegen eigen bachelor",
        "Vooropleiding": "mbo tegen havo/vwo",
        "Geslacht": "mannen tegen vrouwen",
        "Herkomst": "internationaal tegen Nederlands",
        "Leeftijd": f"ouder dan {med_leeftijd} tegen {med_leeftijd} of jonger",
        "Ervaring in het ho": "eerder in het ho tegen nieuw",
    }
    indelingen_van = groep_indelingen(leeftijd_orde)
    groepen = []
    for dnaam, f, _orde in dims:
        x = gx.with_columns(f.fill_null(pl.lit(ONBEKEND)).alias("_groep"))
        agg = x.group_by("_groep").agg(pl.len().alias("n"), pl.col("uit").sum().alias("k"))
        rijen = {g: (n, k) for g, n, k in agg.rows()}
        indelingen, (zij_a, zij_b) = indelingen_van[dnaam]
        i = kies_index([(g, n) for g, (n, _) in rijen.items()], indelingen)
        t_rijen, v, na, nb, ka, kb = [], None, None, None, None, None
        if i is not None:
            tot_n = sum(n for n, _ in rijen.values())
            for naam_, st in indelingen[i]:
                n = sum(rijen.get(g, (0, 0))[0] for g in st)
                if n == 0:
                    continue
                k = sum(rijen.get(g, (0, 0))[1] for g in st)
                lo, hi = wilson(k, n)
                t_rijen.append({"groep": naam_, "n": n, "uitval": 100 * k / n, "lo": lo, "hi": hi,
                                "aandeel": 100 * n / tot_n})  # fmt: skip
            # het contrast kan als beide kanten uit getoonde segmenten bestaan
            segs = [st for _, st in indelingen[i]]
            if all(st <= zij or not st & zij for st in segs for zij in (zij_a, zij_b)):
                na = sum(rijen.get(g, (0, 0))[0] for g in zij_a)
                nb = sum(rijen.get(g, (0, 0))[0] for g in zij_b)
                ka = sum(rijen.get(g, (0, 0))[1] for g in zij_a)
                kb = sum(rijen.get(g, (0, 0))[1] for g in zij_b)
                if na >= MIN_N and nb >= MIN_N:
                    v = verschil(ka, na, kb, nb)
                else:
                    na = nb = None
        groepen.append(
            {
                "naam": dnaam,
                "groepen": t_rijen,
                "contrast": {
                    "label": LABELS[dnaam],
                    "d": v["d"] if v else None,
                    "lo": v["lo"] if v else None,
                    "hi": v["hi"] if v else None,
                    "zeker": v["zeker"] if v else False,
                    "oordeel": oordeel_groep(v, is_master),
                    "na": na,
                    "nb": nb,
                    "pa": 100 * ka / na if v else None,
                    "pb": 100 * kb / nb if v else None,
                },
            }
        )
    cz = [g for g in groepen if g["contrast"]["d"] is not None]
    groot = cz[eerste_max([abs(g["contrast"]["d"]) for g in cz])] if cz else None
    if groot is None:
        groepen_kop = "Te weinig studenten om groepen te vergelijken"
    elif not groot["contrast"]["zeker"] or abs(groot["contrast"]["d"]) < 5:
        groepen_kop = (
            "Geen duidelijke verschillen tussen groepen in gestopt zonder diploma"
            if is_master
            else "Geen duidelijke verschillen in uitval tussen groepen"
        )
    else:
        d_ = groot["contrast"]["d"]
        groepen_kop = f"Grootste verschil: {groot['contrast']['label']}, {pp(d_)} {'meer' if d_ > 0 else 'minder'} {'gestopt' if is_master else 'uitval'}"
    pag_groepen = {
        "kop": groepen_kop,
        "groepen": groepen,
        "gem": gem_g,
        "venster": periode(POOL_G5),
        "wat": f"gestopt zonder diploma binnen {horizon} jaar" if is_master else "uitval na 1 jaar",
        "noot": (
            (
                f"Cohorten {periode(POOL_G5)} samen ({n_tekst(gx.height)}). "
                if POOL_G5
                else "Nog geen waarneembaar cohort. "
            )
            + "Balken: aandeel dat "
            + ("zonder diploma gestopt is" if is_master else "na 1 jaar uitvalt")
            + ". Geen duidelijk verschil: het 95%-betrouwbaarheidsinterval van het verschil raakt de nul"
            + (
                " (in procentpunt: "
                + "; ".join(
                    f"{g['naam'].lower()} {nl(g['contrast']['lo'])} tot {nl(g['contrast']['hi'])}".replace("-", "−")
                    for g in cz
                )
                + ")"
                if cz
                else ""
            )
            + ". "
            + f"Een groep onder {MIN_N} gaat samen met een verwante groep ({'bijv. de leeftijden ernaast' if is_master else 'bijv. havo en vwo, of de leeftijden ernaast'}); "
            + "lukt dat niet zonder een kleine groep te verraden, dan staat er: te weinig studenten om te vergelijken."
        ),
    }

    # ---- regels (onzekerheidsbewust) ---------------------------------------------------------------------------
    uit_kort = "Gestopt" if is_master else "Uitval"   # zelfde woord als de tegel
    uitval_zin = (
        f"Het aandeel dat zonder diploma stopt binnen {horizon} jaar"
        if is_master
        else "De uitval na 1 jaar"
    )
    rend_zin = f"Het aandeel met een diploma binnen {rend_kpi} jaar" + (" (herinschrijvers)" if herinschr else "")
    G = GEWICHT
    regels = [
        regel("uitval_nieuw", G["uitval_nieuw"], lambda: nieuw_regel(W_UIT, 5, uit_kort, uitval_zin, vgl_kort)),
        regel("uitval_vgl", G["uitval_vgl"], lambda: vergelijk_regel(W_UIT, 5, uit_kort, uitval_zin, vgl_kort)),
        regel(
            "uitval_trend",
            G["uitval_trend"],
            lambda: trend_regel(pool_trend(pc_o, u_k, u_n), 5, uit_kort, uitval_zin),
        ),
        regel("rend_nieuw", G["rend_nieuw"], lambda: nieuw_regel(W_REND, 5, "Rendement", rend_zin, vgl_kort)),
        regel("rend_vgl", G["rend_vgl"], lambda: vergelijk_regel(W_REND, 5, "Rendement", rend_zin, vgl_kort)),
        regel(
            "rend_trend",
            G["rend_trend"],
            lambda: trend_regel(pool_trend(pc_o, r_k, r_n), 5, "Rendement", rend_zin),
        ),
        regel(
            "switch_nieuw",
            G["switch_nieuw"],
            lambda: None
            if is_master
            else nieuw_regel(W_SW, 3, "Switch", "De switch binnen 1 jaar", vgl_kort),
        ),
        regel(
            "switch_vgl",
            G["switch_vgl"],
            lambda: None
            if is_master
            else vergelijk_regel(W_SW, 3, "Switch", "De switch binnen 1 jaar", vgl_kort),
        ),
        regel("instroom", G["instroom"], lambda: instroom_regel(n_coh, L)),
        regel("groep_kloof", G["groep_kloof"], lambda: groepkloof_regel(groot, POOL_G5, is_master)),
    ]
    uitkomsten = [x for x in regels if x is not None]
    for x in uitkomsten:  # de korte kop in "wat valt op" noemt de groep kort; de tekst eronder noemt de instelling
        x["kort"] = x["kort"].replace(vgl_kort, opl.vgl_type)
    uitkomsten.sort(key=lambda x: -x["score"])  # stabiel: gelijke scores houden hun volgorde
    gevuurd = [x["id"] for x in uitkomsten]
    # per indicator een afwijkingsregel (nieuwste of gepoold): de hoogste scoort, de rest valt weg
    gezien: set[str] = set()
    uniek = []
    for x in uitkomsten:
        ind = INDICATOR.get(x["id"])
        if ind is not None:
            if ind in gezien:
                continue
            gezien.add(ind)
        uniek.append(x)
    uitkomsten = uniek
    context = [
        c
        for c in (
            context_regel(W_UIT, uitval_label, vgl_kort) if "uitval" not in gezien else None,
            context_regel(W_REND, rend_label, vgl_kort) if "rend" not in gezien else None,
        )
        if c is not None
    ]
    opvallend = (uitkomsten + context)[:3]
    lead = (
        uitkomsten[0]["kop"]
        if uitkomsten
        else f"Geen zekere uitschieters: de opleiding verschilt niet duidelijk van {vgl_kort}."
    )
    print("regels: " + ", ".join(f"{x['id']} ({x['score']:.2f})" for x in uitkomsten))

    # ---- bijlage: kengetallen per cohort -----------------------------------------------------------------------
    tab_j = JAREN[-6:]
    spec = {"uitval": (u_k, u_n), "switch": None if is_master else ("k_s", "n_u")}
    for i_, k_ in enumerate(rend_k[:3]):
        spec[f"r{i_ + 1}"] = (f"k_r{k_}", f"n_r{k_}")
    spec["rh"] = ("k_rh", "n_rh") if herinschr else None

    def tab(pc: dict) -> list[dict]:
        return [
            {
                "jaar": j,
                "n": None if pc[j]["n"] < MIN_N else pc[j]["n"],
                **{c: p100(pc[j][kn[0]], pc[j][kn[1]]) if kn else None for c, kn in spec.items()},
            }
            for j in tab_j
        ]

    def gemiddeld(pc: dict) -> dict:
        """De vergelijkingsgroep als een regel: alle tabel-cohorten samen (n: gemiddeld per cohort)."""
        n_gem = sum(pc[j]["n"] for j in tab_j) / len(tab_j)
        return {
            "n": round(n_gem) if n_gem >= MIN_N else None,
            **{
                c: p100(som(pc, tab_j, kn[0]), som(pc, tab_j, kn[1])) if kn else None
                for c, kn in spec.items()
            },
        }

    kolommen = [
        {"k": "n", "t": "Eerstejaars", "e": "n"},
        {"k": "uitval", "t": f"Gestopt {horizon} jr" if is_master else "Uitval 1 jr", "e": "%"},
    ]
    if not is_master:
        kolommen.append({"k": "switch", "t": "Switch 1 jr", "e": "%"})
    kolommen += [
        {"k": "r1", "t": f"Diploma {rend_k[0]} jr", "e": "%"},
        {"k": "r2", "t": f"Diploma {rend_k[1]} jr", "e": "%"},
    ]
    if len(rend_k) > 2:
        kolommen.append({"k": "r3", "t": f"Diploma {rend_k[2]} jr", "e": "%"})
    if herinschr:
        kolommen.append({"k": "rh", "t": f"Herinschr. {rend_kpi} jr", "e": "%"})

    pag_bijlage = {
        "opl": tab(pc_o),
        "vgl_gem": gemiddeld(pc_v),
        "kolommen": kolommen,
        "regels": [
            {"id": "uitval_nieuw", "r": f"{uit_kort}: nieuwste cohort",
             "d": f"nieuwste cohort (minstens {MIN_N_REGEL}) tegen {opl.vgl_type}", "drempel": "5 pp"},
            {"id": "uitval_vgl", "r": f"{uit_kort}: 3 cohorten",
             "d": f"laatste 3 cohorten samen tegen {opl.vgl_type}", "drempel": "5 pp"},
            {"id": "rend_nieuw", "r": "Rendement: nieuwste cohort",
             "d": f"nieuwste cohort (minstens {MIN_N_REGEL}) tegen {opl.vgl_type}", "drempel": "5 pp"},
            {"id": "rend_vgl", "r": "Rendement: 3 cohorten",
             "d": f"laatste 3 cohorten samen tegen {opl.vgl_type}", "drempel": "5 pp"},
            {"id": "switch_nieuw", "r": "Switch: nieuwste cohort",
             "d": f"nieuwste cohort (minstens {MIN_N_REGEL}) tegen {opl.vgl_type}", "drempel": "3 pp"},
            {"id": "switch_vgl", "r": "Switch: 3 cohorten",
             "d": f"laatste 3 cohorten samen (zelfde niveau) tegen {opl.vgl_type}", "drempel": "3 pp"},
            {"id": "instroom", "r": "Instroom verandert",
             "d": "laatste cohort tegen het gemiddelde van de 3 daarvoor", "drempel": "20%"},
            {"id": "groep_kloof", "r": "Verschil tussen groepen",
             "d": "grootste vaste vergelijking (deze pagina)", "drempel": "10 pp"},
            {"id": "uitval_trend", "r": f"{uit_kort} verandert",
             "d": "laatste 3 cohorten tegen de 3 daarvoor", "drempel": "5 pp"},
            {"id": "rend_trend", "r": "Rendement verandert",
             "d": "laatste 3 cohorten tegen de 3 daarvoor", "drempel": "5 pp"},
        ],
        "gevuurd": gevuurd,
    }

    if is_master:  # geen switch bij een master
        pag_bijlage["regels"] = [r_ for r_ in pag_bijlage["regels"] if not r_["id"].startswith("switch")]
    for r_ in pag_bijlage["regels"]:
        r_["gewicht"] = f"{GEWICHT[r_['id']]:.1f}".replace(".", ",")

    # ---- export ---------------------------------------------------------------------------------------------------
    definities = [
        {"t": "Cohort", "d": "eerstejaars van de opleiding: hoofdinschrijving, eerste jaar in deze opleiding bij de instelling, geen schakelprogramma."},
        {
            "t": "Gestopt" if is_master else "Uitval",
            "d": (
                f"niet meer ingeschreven bij de instelling {horizon} jaar na instroom en geen diploma."
                if is_master
                else "niet ingeschreven bij de instelling op 1 oktober van jaar 2 en geen diploma."
            ),
        },
    ]  # fmt: skip
    if not is_master:
        definities.append(
            {
                "t": "Switch",
                "d": "op 1 oktober van jaar 2 bij een andere opleiding van hetzelfde niveau, niet meer bij deze.",
            }
        )
    definities.append(
        {
            "t": "Rendement",
            "d": f"diploma van de instelling op hetzelfde niveau binnen k jaar; waarneembaar als instroomjaar + k niet na {L} ligt.",
        }
    )
    if herinschr:
        definities.append(
            {
                "t": "Herinschrijver",
                "d": "in jaar 2 nog ingeschreven bij deze opleiding (of al diploma).",
            }
        )
    if door is not None:
        definities.append(
            {
                "t": "Doorstroom",
                "d": (
                    "na het Ad-diploma naar een hbo-bachelor van de instelling; telt niet als switch."
                    if opl.type == "ad"
                    else "na het bachelordiploma naar een master; telt niet als switch."
                ),
            }
        )
    definities += [
        {"t": "Vergelijking", "d": f"{vgl_lang}; telt alleen cijfers die die opleidingen zelf tonen."},
        {"t": "Venster", "d": f"laatste waarneembare cohort, plus de laatste {POOL} cohorten samen; altijd met n."},
        {"t": "Privacy", "d": f"percentages vanaf n = {MIN_N}; kleine groepen gaan samen met een verwante groep en cohorten onder {MIN_N} tellen niet mee in sommen, zodat geen aantal onder {MIN_N} af te leiden is (ook niet met andere factsheets)."},
        {"t": "Nominaal", "d": opl.nom_noot},
    ]  # fmt: skip

    if assets is None:
        assets = standaard_assets()
    return {
        "meta": {
            "opleiding": zonder_prefix(naam),
            "type": opl.type,
            "type_label": TYPE_LABEL[opl.type],
            "master": is_master,
            "vorm": opl.vorm,
            "croho": opl.code,
            "croho_extra": r_vector([c for c in dict.fromkeys(opl.ruwe_codes) if c != opl.code]),
            "instelling": inst.inst_naam,
            "demo": inst.is_demo,
            "vgl_kort": vgl_kort,
            "vgl_lang": vgl_lang,
            "min_n": MIN_N,
            "min_n_regel": MIN_N_REGEL,
            "peildatum": f"1 oktober {L}",
            "bron": "1CijferHO",
            "nominaal": nom,
            "nominaal_tekst": opl.nom_tekst,
            "nominaal_gevonden": opl.nominaal_gevonden,
            "nominaal_noot": opl.nom_noot,
            "horizon": horizon,
            "uitval_label": uitval_label,
            "rend_label": rend_label,
            "stapel_namen": STAPEL_NAAM,
            "assets": assets,
            **({"logo": logo} if logo else {}),
        },
        "lead": lead,
        "opvallend": opvallend,
        "kerncijfers": kerncijfers,
        "instroom": pag_instroom,
        "eerste": pag_eerste,
        "succes": pag_succes,
        "groepen": pag_groepen,
        "bijlage": pag_bijlage,
        "definities": definities,
    }


def standaard_assets() -> str:
    """Map met de Npuls-assets als file-URL: `NPULS_ASSETS_DIR`, anders de assets in het pakket."""
    pad = os.environ.get("NPULS_ASSETS_DIR")
    pad = Path(pad) if pad else Path(__file__).resolve().parent / "assets"
    return pad.resolve().as_uri() + "/"


# ---- onderdelen met eigen logica ------------------------------------------------------------------------------------
def herkomst_master(inst: Instelling, opl: Opleiding, coh: pl.DataFrame) -> pl.DataFrame:
    """Herkomst van masterstudenten: eigen bachelor, andere bachelor, andere instelling of buitenland.

    Eigen bachelor: bachelordiploma van deze instelling voor de masterstart (diplomajaar <= instroomjaar).
    De aansluitende bachelor is die met dezelfde naam, anders de bachelor die de meeste studenten levert.
    """
    bd = (
        coh.select("pnr", "jaar")
        .join(inst.dipl.filter(pl.col("dlaag") == "bachelor"), on="pnr", how="inner")
        .filter(pl.col("dj") <= pl.col("jaar"))
        .sort("dj", descending=True, maintain_order=True)
        .unique(subset=["pnr", "jaar"], keep="first", maintain_order=True)
        .select("pnr", "jaar", pl.col("code").alias("bcode"))
    )
    namen = pl.DataFrame(
        {"bcode": list(inst.naam_van), "bnaam": list(inst.naam_van.values())},
        schema={"bcode": pl.String, "bnaam": pl.String},
    ).filter(pl.col("bcode").is_not_null())
    d = coh.join(bd, on=["pnr", "jaar"], how="left").join(namen, on="bcode", how="left")
    zelfde = f"B {zonder_prefix(opl.naam)}"
    if zelfde in set(inst.r["naam"].drop_nulls().to_list()):
        aansl = zelfde
    else:
        aansl = meest_voorkomend(d["bnaam"].to_list())
    ho_deel = pl.col("ho_voor") // 100
    eigen = pl.col("bnaam").is_not_null() & (
        (pl.col("bnaam") == aansl) if aansl is not None else pl.lit(False)
    )
    herkomst = (
        pl.when(eigen)
        .then(
            pl.lit("eigen bachelor (") + pl.lit(zonder_prefix(aansl) if aansl else "") + pl.lit(")")
        )
        .when(pl.col("bnaam").is_not_null())
        .then(pl.lit("andere bachelor van de instelling"))
        # geen bachelordiploma in de inschrijvingen, wel volgens 1CHO: hoogste vooropleiding binnen het ho bij deze instelling
        .when((pl.col("ho_voor_inst") == inst.inst_code) & ho_deel.is_in([8, 9]))
        .then(pl.lit("andere bachelor van de instelling"))
        .when(ho_deel.is_in([9, 11, 7, 12, 13]))
        .then(pl.lit("andere wo-instelling"))
        .when(ho_deel.is_in([6, 8, 10]))
        .then(pl.lit("hbo"))
        .when(pl.col("vo_oms").str.to_lowercase().str.contains("buitenlands"))
        .then(pl.lit("buitenland"))
        .otherwise(pl.lit("overig of onbekend"))
    )
    return d.with_columns(herkomst.alias("herkomst"))


def bouw_doorstroom(inst: Instelling, opl: Opleiding, coh: pl.DataFrame, vgl: pl.DataFrame) -> dict:
    """Doorstroom na het diploma naar een vervolgopleiding bij de instelling (telt niet als switch).

    Bachelor: naar een master. Ad: naar een hbo-bachelor (de gebruikelijke vervolgstap).
    """
    L = inst.L
    if opl.type == "ad":
        vervolg, mv, diploma = "bachelor", "Bachelors", "het Ad-diploma"
        codes = inst.r.filter(pl.col("type") == "hbo_ba")["code"].unique().to_list()
        doel = pl.col("code").is_in(codes)
    else:
        vervolg, mv, diploma = "master", "Masters", "het bachelordiploma"
        doel = pl.col("laag") == "master"
    master_ins = inst.ins.filter(doel).select(
        "pnr", pl.col("jaar").alias("mjaar"), pl.col("code").alias("mcode"), "_i"
    )

    def dd(d: pl.DataFrame) -> dict:
        g = d.filter(pl.col("dj_eigen").is_not_null(), pl.col("dj_eigen") + 1 <= L)
        m = (
            g.select("pnr", "jaar", "dj_eigen")
            .join(master_ins, on="pnr", how="inner")
            .filter(pl.col("mjaar") >= pl.col("dj_eigen"))
            .sort("mjaar", "_i")
            .unique(subset=["pnr", "jaar"], keep="first", maintain_order=True)
        )
        direct = m.filter(pl.col("mjaar") <= pl.col("dj_eigen") + 1)
        namen = [inst.naam_van.get(c) for c in direct["mcode"].to_list()]
        telling: dict = {}
        for nm in namen:
            telling[nm] = telling.get(nm, 0) + 1
        naar = sorted(telling.items(), key=lambda t: (-t[1], t[0] is None, t[0] or ""))
        return {"n": g.height, "direct": direct.height, "ooit": m.height, "naar": naar}

    o = dd(coh)
    # vergelijking: som over de andere opleidingen met elk minstens MIN_N gediplomeerden (zie per_cohort_vgl)
    leden = [x for x in (dd(d) for d in per_lid(vgl)) if x["n"] >= MIN_N]
    v = {"n": sum(x["n"] for x in leden), "direct": sum(x["direct"] for x in leden)}
    if o["n"] < MIN_N:
        return {"leeg": "Te weinig gediplomeerden om doorstroom te tonen."}
    top = [(nm, n) for nm, n in o["naar"] if n >= MIN_N and nm is not None]
    rest = o["direct"] - sum(n for _, n in top)
    if 0 < rest < MIN_N and top:
        top = top[:-1]
        rest = o["direct"] - sum(n for _, n in top)
    if 0 < rest < MIN_N:  # geen zichtbare master meer om erbij te voegen: de rest zelf is een kleine cel
        rest = None
    # een percentage met n >= MIN_N mag, ook bij een kleine teller (besluit privacy, zie README)
    vgl_ok = v["n"] >= MIN_N
    kop = f"{pct(100 * o['direct'] / o['n'])} van de gediplomeerden begint binnen 1 jaar aan een {vervolg} bij de instelling"
    return {
        "kop": kop,
        "vervolg": vervolg,
        "direct": 100 * o["direct"] / o["n"],
        "ooit": 100 * o["ooit"] / o["n"],
        "n": o["n"],
        "vgl": 100 * v["direct"] / v["n"] if vgl_ok else None,
        "lijst": [{"naam": zonder_prefix(nm), "n": n} for nm, n in top],
        "rest": rest,
        "noot": (
            f"Eerstejaars van deze opleiding met {diploma} (alle cohorten, n = {nl(o['n'])}). "
            f"Direct = {vervolg}inschrijving bij de instelling uiterlijk het studiejaar na het diploma; "
            + f"ooit: {pct(100 * o['ooit'] / o['n'])}. "
            + f"{mv} onder {MIN_N} vallen onder andere."
        ),
    }
