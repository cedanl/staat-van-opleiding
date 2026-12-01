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
from .opmaak import is_na, nl, pct, pp, zonder_prefix
from .regels import (
    MIN_N_REGEL,
    POOL,
    complement_index,
    context_regel,
    groepkloof_regel,
    instroom_regel,
    onderdruk,
    p100,
    pool_trend,
    regel,
    trend_regel,
    venster,
    venster_tekst,
    vergelijk_regel,
    verschil,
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


# ---- hoofdfunctie ---------------------------------------------------------------------------------------------------
def bouw_factsheet(inst: Instelling, opl: Opleiding, assets: str | None = None) -> dict:
    """Bereken alles voor een opleiding en geef het datamodel (dict) voor het template."""
    if opl.coh.height == 0:
        raise ValueError(f"Geen eerstejaars-cohort voor {opl.naam} ({opl.vorm})")
    verrijk_opleiding(inst, opl)
    L = inst.L
    coh, vgl = opl.coh, opl.vgl
    is_master, laag = opl.is_master, opl.laag
    nom, horizon = opl.nom, opl.horizon
    rend_k, rend_kpi, herinschr = opl.rend_k, opl.rend_kpi, opl.herinschr
    vgl_kort, vgl_lang = opl.vgl_kort, opl.vgl_lang
    naam = opl.naam

    JAREN = list(range(L - 11, L + 1))
    pc_o = per_cohort(coh, JAREN, L, rend_k, herinschr, rend_kpi)
    pc_v = per_cohort(vgl, JAREN, L, rend_k, herinschr, rend_kpi)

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

    W_UIT = venster(pc_o, pc_v, u_k, u_n)
    W_SW = None if is_master else venster(pc_o, pc_v, "k_s", "n_u")
    W_REND = venster(pc_o, pc_v, r_k, r_n)
    W_REND_NOM = venster(pc_o, pc_v, f"k_r{nom}", f"n_r{nom}") if is_master else None

    def reeks(kkol: str, nkol: str, pc: dict = pc_o) -> list[dict]:
        return [{"jaar": j, "v": p100(pc[j][kkol], pc[j][nkol]), "n": pc[j][nkol]} for j in JAREN]

    # ---- cover: kerncijfers -----------------------------------------------------------------------------------
    def kc(id_: str, label: str, w: dict | None) -> dict:
        if w is None:
            return {"id": id_, "label": label, "leeg": True, "sub": "nog niet waarneembaar"}
        return {
            "id": id_,
            "label": label,
            "sub": f"cohort {w['jaar']} · n = {w['n']}",
            "waarde": pct(w["o"]),
            "o": w["o"],
            "o3": w["o3"],
            "v3": w["v3"],
            "n3": w["n3"],
            "nv3": w["nv3"],
            "venster": f"{w['van']}–{w['tot']}",
        }

    inst_n = [n_coh(j) for j in JAREN]
    instroom_kc = {
        "id": "instroom",
        "label": "Instroom",
        "sub": f"eerstejaars opleiding {L}",
        "waarde": nl(n_coh(L)),
        "gem3": sum(n_coh(j) for j in range(L - 3, L)) / 3,
        "spark": [{"jaar": j, "n": n} for j, n in zip(JAREN, inst_n, strict=True)],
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

    trend = {
        "uitval": {"label": uitval_label, "opl": reeks(u_k, u_n), "vgl": reeks(u_k, u_n, pc_v)},
        "rend": {"label": rend_label, "opl": reeks(r_k, r_n), "vgl": reeks(r_k, r_n, pc_v)},
        "noot": (
            f"Per instroomcohort; punten met minder dan {MIN_N} studenten tonen we niet. "
            + (
                f"Gestopt = niet meer ingeschreven bij de instelling {horizon} jaar na instroom en geen diploma. "
                if is_master
                else "Uitval = niet ingeschreven bij de instelling op 1 oktober van jaar 2 en geen diploma (vaste horizon). "
            )
            + (
                f"Rendement: herinschrijvers (in jaar 2 nog in deze opleiding), diploma van de instelling op hetzelfde niveau binnen {rend_kpi} jaar. "
                if herinschr
                else f"Rendement: diploma van de instelling op hetzelfde niveau binnen {rend_kpi} jaar. "
            )
        ),
    }
    t = pool_trend(pc_o, u_k, u_n)
    if t is None or t["n0"] < MIN_N or t["n1"] < MIN_N:
        trend_kop = f"{uitval_label} en rendement per cohort"
    else:
        v = verschil(t["k1"], t["n1"], t["k0"], t["n0"])
        if not v["zeker"] or abs(v["d"]) < 3:
            lager = uitval_label.lower()
            trend_kop = f"{lager[0].upper()}{lager[1:]} is stabiel over de cohorten"
        else:
            trend_kop = (
                f"{uitval_label} {'stijgt' if v['d'] > 0 else 'daalt'}: "
                f"{pct(100 * t['k0'] / t['n0'])} → {pct(100 * t['k1'] / t['n1'])}"
            )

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
    lv = eigen_bachelor + HERKOMST_VASTE_ORDE
    if is_master:
        volume = []
        for j in JAREN:
            x = vol.filter(pl.col("jaar") == j)
            o = onderdruk(tel(x, pl.col("herkomst")))
            niveau = lv + ["overig"]
            o = sorted(o, key=lambda t_: niveau.index(t_[0]) if t_[0] in niveau else len(niveau))
            volume.append({"jaar": j, "n": x.height, "delen": als_rijen(o)})
        herk_lv = r_vector(
            list(
                dict.fromkeys(
                    h
                    for h in coh["herkomst"].to_list()
                    if h is not None and h.startswith("eigen bachelor")
                )
            )
            + HERKOMST_VASTE_ORDE
            + ["overig"]
        )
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

    def leeftijd_klasse() -> pl.Expr:
        a = pl.col("leeftijd")
        m = med_leeftijd
        return (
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

    leeftijd_orde = [f"{med_leeftijd - 1} of jonger", str(med_leeftijd), str(med_leeftijd + 1),
                     f"{med_leeftijd + 2} of ouder"]  # fmt: skip
    dims = []
    if not is_master:
        dims.append(("Vooropleiding", pl.col("voorop"),
                     ["havo", "vwo", "mbo", "ho", "buitenlands", "overig", "onbekend"]))  # fmt: skip
    dims.append(("Geslacht", pl.col("geslacht"), ["vrouw", "man"]))
    dims.append(("Leeftijd", leeftijd_klasse(), leeftijd_orde))
    dims.append(("Herkomst", pl.col("int_lab"), ["Nederlands", "internationaal"]))
    if not is_master:
        dims.append(("Ervaring in het ho", pl.col("nieuw_ho"),
                     ["nieuw in het ho", "eerder in het ho", "onbekend"]))  # fmt: skip
    if is_master:
        dims.append((
            "Vorige opleiding",
            pl.when(pl.col("herkomst").str.contains(RE_EIGEN_OF_ANDERE_BACHELOR))
            .then(pl.lit("bachelor bij deze instelling"))
            .otherwise(pl.lit("elders of onbekend")),
            ["bachelor bij deze instelling", "elders of onbekend"],
        ))  # fmt: skip

    P_NU = list(range(L - 4, L + 1))
    P_VOOR = list(range(L - 9, L - 4))
    samenstelling = []
    for dnaam, f, orde in dims:
        x = coh.filter(pl.col("jaar").is_in(P_NU + P_VOOR)).with_columns(
            f.alias("_groep"),
            pl.col("jaar").is_in(P_NU).alias("_nu"),
        )
        nu = onderdruk(tel(x.filter(pl.col("_nu")), pl.col("_groep")))
        vo = onderdruk(tel(x.filter(~pl.col("_nu")), pl.col("_groep")))
        nu_d, vo_d = dict(nu), dict(vo)
        gs = [g for g in dict.fromkeys(orde + ["overig"]) if g in nu_d or g in vo_d]
        samenstelling.append(
            {
                "naam": dnaam,
                "groepen": [{"groep": g, "nu": nu_d.get(g), "voor": vo_d.get(g)} for g in gs],
            }
        )

    # verschuiving: grootste verandering in aandeel tussen de twee periodes
    sv = []
    for s in samenstelling:
        rijen = [
            g
            for g in s["groepen"]
            if g["nu"] is not None and g["voor"] is not None and g["groep"] != "overig"
        ]
        tot_nu, tot_voor = sum(g["nu"] for g in rijen), sum(g["voor"] for g in rijen)
        for g in rijen:
            a1, a0 = 100 * g["nu"] / tot_nu, 100 * g["voor"] / tot_voor
            sv.append({"dim": s["naam"], "groep": g["groep"], "a1": a1, "a0": a0, "d": a1 - a0})
    sv.sort(key=lambda q: -abs(q["d"]))

    def groei(pc: dict) -> float:
        nu = sum(pc[j]["n"] for j in P_NU if j in pc)
        voor = sum(pc[j]["n"] for j in P_VOOR if j in pc)
        return nu / max(1, voor) * 100 - 100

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
        xnu = coh.filter(pl.col("jaar").is_in(P_NU))["herkomst"].to_list()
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
        volume_kop = f"{pct(None if e is None else 100 * e)} van de masterstudenten deed de bachelor bij deze instelling"
    else:
        volume_kop = f"Instroom per cohort: {n_coh(L)} in {L}"

    def teken(x: float) -> str:
        return "+" if x >= 0 else "−"

    if sv and abs(sv[0]["d"]) >= 5:
        s0 = sv[0]
        samenstelling_kop = (
            f"Aandeel {s0['groep']} ({s0['dim'].lower()}) {'steeg' if s0['d'] > 0 else 'daalde'} "
            f"van {pct(s0['a0'])} naar {pct(s0['a1'])}"
        )
    else:
        samenstelling_kop = "De samenstelling van de instroom is stabiel"

    if top_p and top_p[0]["aandeel"] >= 50:
        herkomst_kop = f"{pct(top_p[0]['aandeel'])} woont in {top_p[0]['prov']}"
    elif top_p:
        herkomst_kop = f"De meeste studenten wonen in {top_p[0]['prov']}"
    else:
        herkomst_kop = "Te weinig studenten per provincie"

    andere_vormen = [f"{v} {n}" for v, n in opl.vormen if v != opl.vorm]
    pag_instroom = {
        "kop": (
            f"{coh.filter(pl.col('jaar').is_in(P_NU)).height} eerstejaars in {min(P_NU)}–{L}: "
            f"{teken(groei(pc_o))}{pct(abs(groei(pc_o)))} tegen de vijf jaar ervoor; bij {vgl_kort} "
            f"{teken(groei(pc_v))}{pct(abs(groei(pc_v)))}"
        ),
        "volume": volume,
        "herkomst_lv": herk_lv,
        "master": is_master,
        "volume_kop": volume_kop,
        "samenstelling": samenstelling,
        "p_nu": f"{min(P_NU)}–{L}",
        "p_voor": f"{min(P_VOOR)}–{max(P_VOOR)}",
        "samenstelling_kop": samenstelling_kop,
        "tegels": herk,
        "herkomst_kop": herkomst_kop,
        "noot_volume": (
            f"Eerstejaars van de opleiding (hoofdinschrijving, {opl.vorm}, geen schakelprogramma). "
            + (
                "Herkomst: bachelordiploma van de instelling uit de inschrijvingen; anders de hoogste vooropleiding binnen het ho. Groepen onder 10 vallen onder overig. "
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
            f"Aantal eerstejaars per groep in {min(P_NU)}–{L} tegen {min(P_VOOR)}–{max(P_VOOR)}. "
            f"Groepen onder {MIN_N} vallen onder overig."
        ),
        "noot_herkomst": (
            f"Woonplaats van eerstejaars {min(P_NU)}–{L} met een Nederlandse postcode"
            + ("" if n_verborgen == 1 else f" ({n_tekst(n_nl)})")
            + ". Provincie benaderd uit de postcode."
        ),
    }

    # ---- eerste jaar (alleen Ad en bachelor) -----------------------------------------------------------------
    if not is_master:
        # zonder waarneembaar cohort van minstens MIN_N is er niets te tonen: lege tegels
        if W_UIT is None:
            j1 = coh.clear()
            uit_venster = "nog niet waarneembaar"
        else:
            j1 = coh.filter(pl.col("obs1"), pl.col("jaar").is_between(W_UIT["van"], W_UIT["tot"]))
            uit_venster = f"{W_UIT['van']}–{W_UIT['tot']}"
        route_groepen = ["havo", "vwo", "mbo", "overig"]
        vg = (
            pl.when(pl.col("voorop").is_in(["havo", "vwo", "mbo"]))
            .then(pl.col("voorop"))
            .otherwise(pl.lit("overig"))
        )
        route_x = {g: j1.filter(vg == g) for g in route_groepen}
        # complement: het totaal is bekend (n van het venster), dus bij een verborgen groep
        # verbergen we ook de kleinste zichtbare, met n en al
        extra = complement_index([route_x[g].height for g in route_groepen])
        route = []
        for i, g in enumerate(route_groepen):
            x = route_x[g]
            if i == extra:
                route.append({"groep": g, "n": None, "toon": False, "klein": False, "delen": []})
                continue
            if x.height < MIN_N:
                route.append({"groep": g, "n": x.height, "toon": False, "klein": True, "delen": []})
                continue
            u = (
                pl.when(pl.col("st1").is_in(["Nog bezig", "Diploma eigen opleiding"]))
                .then(pl.lit("Doorgaan"))
                .when(pl.col("st1") == "Switch")
                .then(pl.lit("Switch"))
                .when(pl.col("st1") == "Uitval")
                .then(pl.lit("Uitval"))
                .otherwise(pl.lit("Ander niveau of elders"))
            )
            o = onderdruk(tel(x, u))
            if not o:
                route.append({"groep": g, "n": x.height, "toon": False, "klein": False, "delen": []})
            else:
                route.append({"groep": g, "n": x.height, "toon": True, "klein": False,
                              "delen": aandelen(o)})  # fmt: skip
        zichtbaar = [x for x in route if x["toon"]]
        if len(zichtbaar) < 2:
            route_kop = "Uitkomst na 1 jaar per vooropleiding"
        else:
            uv = []
            for x in zichtbaar:
                d_ = [q for q in x["delen"] if q["groep"] == "Uitval"]
                uv.append(d_[0]["aandeel"] if d_ else None)
            i = eerste_max(uv)
            route_kop = (
                f"Studenten met {zichtbaar[i]['groep']} vallen het vaakst uit ({pct(uv[i])})"
            )
        uitv = j1.filter(pl.col("uitval1")).with_columns(
            (
                pl.col("d_uit").is_not_null()
                & (pl.col("d_uit") < pl.date(pl.col("jaar") + 1, 2, 1))
            ).alias("voor_feb")
        )
        vf = 100 * uitv["voor_feb"].mean() if uitv.height >= MIN_N else None
        pag_eerste = {
            "kop": (
                "Uitval na 1 jaar nog niet waarneembaar"
                if W_UIT is None
                else f"{pct(W_UIT['o3'])} stopt in het eerste jaar; {pct(W_UIT['v3'])} bij {vgl_kort}"
            ),
            "uitval": {
                "opl": reeks("k_u", "n_u"),
                "vgl": reeks("k_u", "n_u", pc_v),
                "venster": venster_tekst(W_UIT),
            },
            "switch": {
                "opl": reeks("k_s", "n_u"),
                "vgl": reeks("k_s", "n_u", pc_v),
                "venster": venster_tekst(W_SW),
                "kop": (
                    "Switch nog niet waarneembaar"
                    if W_SW is None
                    else f"{pct(W_SW['o3'])} switcht binnen 1 jaar naar een andere {laag}; {pct(W_SW['v3'])} bij {vgl_kort}"
                ),
            },
            "route": route,
            "route_kop": route_kop,
            "voor_feb": vf,
            "n_uitv": uitv.height,
            "feb_kop": (
                "Te weinig uitvallers om te tonen"
                if vf is None
                else f"{pct(vf)} van de uitvallers schreef zich al vóór 1 februari uit"
            ),
            "noot_uitval": (
                "Uitval = niet ingeschreven bij de instelling op 1 oktober van jaar 2 en geen diploma (vaste horizon). "
                f"Stippellijn: {vgl_lang}."
            ),
            "noot_switch": (
                "Switch = op 1 oktober van jaar 2 ingeschreven bij een andere opleiding van hetzelfde niveau, niet meer bij deze. "
                "Noemer = alle eerstejaars van waarneembare cohorten."
            ),
            "noot_route": (
                f"Uitkomst op 1 oktober van jaar 2, cohorten {uit_venster}. "
                f"Doorgaan = nog in deze opleiding of al diploma. Cellen onder {MIN_N} (en zo nodig de kleinste andere) vallen onder overig."
            ),
            "noot_feb": (
                f"Uitvallers uit cohorten {uit_venster} ({n_tekst(uitv.height)}). "
                "Uitschrijven per 31 augustus betekent: niet opnieuw ingeschreven. "
                "Alleen een uitschrijving vóór 1 februari zegt iets over vroeg stoppen."
            ),
        }
    else:
        pag_eerste = None

    # ---- studiesucces -----------------------------------------------------------------------------------------------
    st_c = sorted(set(coh.filter(pl.col("obsh"))["jaar"].to_list()))[-10:]
    status = []
    for j in st_c:
        x = coh.filter(pl.col("jaar") == j, pl.col("obsh"))
        cnt = tel(x, pl.col("sth"), STATUSSEN)
        o = onderdruk(cnt)
        status.append({"jaar": j, "n": sum(n for _, n in cnt), "delen": aandelen(o) if o else []})
    pool_j = st_c[-POOL:]
    st_pool = coh.filter(pl.col("obsh"), pl.col("jaar").is_in(pool_j))
    st_vgl = vgl.filter(pl.col("obsh"), pl.col("jaar").is_in(pool_j))

    def aand(d: pl.DataFrame, s: str):
        return 100 * (d["sth"] == s).mean() if d.height else None

    rend_trend = [
        {"k": k, "opl": reeks(f"k_r{k}", f"n_r{k}"), "vgl": reeks(f"k_r{k}", f"n_r{k}", pc_v)}
        for k in rend_k
    ]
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
    duur_t = []
    tot_duur = sum(teller.values())
    for jr in range(1, top_jr + 1):
        n = teller.get(jr, 0)
        duur_t.append(
            {
                "jr": jr,
                "n": n,
                "label": f"{jr}+" if jr == top_jr else str(jr),
                "nominaal": jr <= nom,
                "aandeel": 100 * n / tot_duur if tot_duur else 0,
                "toon": n >= MIN_N,
            }
        )
    # complement: is precies een staaf verborgen, verberg dan ook de kleinste getoonde
    if sum(1 for q in duur_t if not q["toon"] and q["n"] > 0) == 1:
        zichtbaar_q = [q for q in duur_t if q["toon"]]
        if zichtbaar_q:
            min(zichtbaar_q, key=lambda q: q["n"])["toon"] = False  # eerste kleinste
    binnen_nom = (
        100 * (duur_df.filter(pl.col("jr") <= nom).height / duur_df.height)
        if duur_df.height
        else None
    )

    door = None
    if not is_master:
        door = bouw_doorstroom(inst, opl, coh, vgl)

    def pool_verdeling(d: pl.DataFrame) -> list[tuple]:
        return onderdruk(tel(d, pl.col("sth"), STATUSSEN))

    po, pv_ = pool_verdeling(st_pool), pool_verdeling(st_vgl)
    po_d, pv_d = dict(po), dict(pv_)
    rows = [s for s in dict.fromkeys(STATUSSEN + ["overig"]) if s in po_d or s in pv_d]
    som_po, som_pv = sum(po_d.values()), sum(pv_d.values())
    pool = [
        {
            "s": s,
            "o": 100 * po_d[s] / som_po if s in po_d else None,
            "v": 100 * pv_d[s] / som_pv if s in pv_d else None,
        }
        for s in rows
    ]
    pag_succes = {
        "kop": (
            "Studiesucces nog niet waarneembaar"
            if not st_pool.height
            else f"{horizon} jaar na instroom heeft {pct(aand(st_pool, 'Diploma eigen opleiding'))} een diploma van deze opleiding; "
            f"{pct(aand(st_vgl, 'Diploma eigen opleiding'))} bij {vgl_kort}"
        ),
        "horizon": horizon,
        "statussen": list(STATUSSEN),
        "status": status,
        "pool": pool,
        "pool_venster": f"{min(pool_j)}–{max(st_c)}" if st_c else "",
        "rend": rend_trend,
        "rend_kop": (
            "Rendement nog niet waarneembaar"
            if W_REND is None
            else f"{rend_label}: {pct(W_REND['o3'])} in cohorten {W_REND['van']}–{W_REND['tot']}; {pct(W_REND['v3'])} bij {vgl_kort}"
        ),
        "duur": duur_t,
        "duur_kop": (
            "Te weinig afgestudeerden voor de studieduur"
            if duur_df.height < MIN_N
            else f"{pct(binnen_nom)} van de afgestudeerden haalt het diploma binnen {nom} jaar"
        ),
        "duur_leeg": duur_df.height < MIN_N,
        "nominaal": nom,
        "door": door,
        "noot_status": (
            f"Situatie {horizon} jaar na instroom (nominaal + 1), per cohort. Elke student telt één keer, in deze volgorde: "
            "diploma eigen opleiding, diploma elders op hetzelfde niveau, nog bezig, switch (zelfde niveau), ander niveau, uitval. "
            f"Cellen onder {MIN_N} vallen onder overig."
        ),
        "noot_rend": (
            f"Diploma van de instelling op hetzelfde niveau binnen k jaar, alle eerstejaars; een cohort telt als instroomjaar + k niet na {L} ligt."
        ),
        "noot_duur": (
            f"Van de afgestudeerden in de eigen opleiding uit cohorten {min(duur_c)}–{max(duur_c)} ({n_tekst(duur_df.height)}): "
            f"studiejaren tot het diploma. {opl.nom_noot}"
        ),
    }

    # ---- groepen: kenmerken en kansengelijkheid (gepoold, met 95%-BI) -----------------------------------------
    POOL_G5 = list(range(W_UIT["tot"] - 4, W_UIT["tot"] + 1)) if W_UIT is not None else []
    gx = coh.filter(
        pl.col("jaar").is_in(POOL_G5), pl.col("obsh") if is_master else pl.col("obs1")
    ).with_columns(((pl.col("sth") == "Uitval") if is_master else pl.col("uitval1")).alias("uit"))
    gem_g = 100 * gx["uit"].mean() if gx.height else None
    CONTRAST = {
        "Vorige opleiding": ("elders of onbekend", "bachelor bij deze instelling"),
        "Vooropleiding": ("mbo", "havo/vwo"),
        "Geslacht": ("man", "vrouw"),
        "Herkomst": ("internationaal", "Nederlands"),
        "Leeftijd": ("ouder", "jonger"),
        "Ervaring in het ho": ("eerder in het ho", "nieuw in het ho"),
    }
    LABELS = {
        "Vorige opleiding": "elders tegen eigen bachelor",
        "Vooropleiding": "mbo tegen havo/vwo",
        "Geslacht": "mannen tegen vrouwen",
        "Herkomst": "internationaal tegen Nederlands",
        "Leeftijd": f"ouder dan {med_leeftijd} tegen {med_leeftijd} of jonger",
        "Ervaring in het ho": "eerder in het ho tegen nieuw",
    }
    groepen = []
    for dnaam, f, orde in dims:
        x = gx.with_columns(f.alias("_groep"))
        rijen = x.group_by("_groep").agg(pl.len().alias("n"), pl.col("uit").sum().alias("k")).rows()
        rijen.sort(key=lambda t_: (t_[0] is None, t_[0] or ""))
        tot_n = sum(n for _, n, _ in rijen)
        t_rijen = []
        for g, n, k in rijen:
            toon = n >= MIN_N
            lo, hi = wilson(k, n) if toon else (None, None)
            t_rijen.append(
                {
                    "groep": g,
                    "n": n,
                    "uitval": 100 * k / n if toon else None,
                    "lo": lo,
                    "hi": hi,
                    "toon": toon,
                    "aandeel": 100 * n / tot_n,
                }
            )
        t_rijen = [q for q in t_rijen if q["groep"] is not None and q["groep"] != "onbekend"]
        t_rijen.sort(key=lambda q: orde.index(q["groep"]) if q["groep"] in orde else len(orde))
        for q in t_rijen:
            q["klein"] = not q["toon"]  # n < MIN_N; hieronder kan een groep ook om privacy vallen
        # complement: is precies een groep verborgen, dan is die uit het totaal af te leiden
        extra = complement_index([q["n"] for q in t_rijen])
        extra_groep = None
        if extra is not None:
            extra_groep = t_rijen[extra]["groep"]
            t_rijen[extra].update(toon=False, uitval=None, lo=None, hi=None, n=None)
        for q in t_rijen:
            if not q["toon"]:
                q["aandeel"] = None  # anders is n uit het aandeel terug te rekenen
        # vast contrast
        cg = CONTRAST[dnaam]
        if dnaam == "Vooropleiding":
            c = pl.col("vo_groep")
        elif dnaam == "Leeftijd":
            c = (
                pl.when(pl.col("leeftijd").is_null())
                .then(None)
                .when(pl.col("leeftijd") > med_leeftijd)
                .then(pl.lit("ouder"))
                .otherwise(pl.lit("jonger"))
            )
        else:
            c = f
        xc = gx.with_columns(c.alias("_c"))
        a, b = xc.filter(pl.col("_c") == cg[0]), xc.filter(pl.col("_c") == cg[1])
        v = (
            verschil(a["uit"].sum(), a.height, b["uit"].sum(), b.height)
            if a.height >= MIN_N and b.height >= MIN_N
            else None
        )
        # het contrast toont n en verschil van zijn twee kanten; zit daar de extra verborgen groep
        # in, dan lekt die alsnog en tonen we het contrast niet
        if dnaam == "Vooropleiding":
            zijden = (["mbo"], ["havo", "vwo"])
        elif dnaam == "Leeftijd":
            zijden = (orde[2:], orde[:2])
        else:
            zijden = ([cg[0]], [cg[1]])
        # ook een kleine groep aan een kant met meer groepen lekt: n van de kant min de zichtbare groepen
        zicht = {q["groep"]: q["toon"] for q in t_rijen}
        meerdere = any(len(z) > 1 for z in zijden)
        contrast_verborgen = (extra_groep is not None and extra_groep in zijden[0] + zijden[1]) or (
            meerdere and any(zicht.get(g) is False for g in zijden[0] + zijden[1])
        )
        if contrast_verborgen:
            v = None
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
                    "na": None if contrast_verborgen else a.height,
                    "nb": None if contrast_verborgen else b.height,
                },
            }
        )
    cz = [g for g in groepen if g["contrast"]["d"] is not None]
    groot = cz[eerste_max([abs(g["contrast"]["d"]) for g in cz])] if cz else None
    if groot is None:
        groepen_kop = "Te weinig studenten om groepen te vergelijken"
    elif not groot["contrast"]["zeker"] or abs(groot["contrast"]["d"]) < 5:
        groepen_kop = "Geen duidelijke verschillen in uitval tussen groepen"
    else:
        d_ = groot["contrast"]["d"]
        groepen_kop = f"Grootste verschil: {groot['contrast']['label']}, {pp(d_)} {'meer' if d_ > 0 else 'minder'} uitval"
    pag_groepen = {
        "kop": groepen_kop,
        "groepen": groepen,
        "gem": gem_g,
        "venster": f"{min(POOL_G5)}–{max(POOL_G5)}" if POOL_G5 else "",
        "wat": f"gestopt zonder diploma binnen {horizon} jaar" if is_master else "uitval na 1 jaar",
        "noot": (
            (
                f"Cohorten {min(POOL_G5)}–{max(POOL_G5)} samen ({n_tekst(gx.height)}). "
                if POOL_G5
                else "Nog geen waarneembaar cohort. "
            )
            + "Stip = "
            + ("gestopt zonder diploma" if is_master else "uitval na 1 jaar")
            + f", lijn = 95%-betrouwbaarheidsinterval; streep = gemiddelde {pct(gem_g)}. "
            "Verschil: vaste vergelijking per kenmerk, met 95%-BI; een verschil telt als het interval de nul niet raakt. "
            f"Groepen onder {MIN_N} (en zo nodig de kleinste andere) tonen we niet."
        ),
    }

    # ---- regels (onzekerheidsbewust) ---------------------------------------------------------------------------
    uitval_zin = (
        f"Het aandeel dat zonder diploma stopt binnen {horizon} jaar"
        if is_master
        else "De uitval na 1 jaar"
    )
    regels = [
        regel("uitval_vgl", 1.0, lambda: vergelijk_regel(W_UIT, 5, "Uitval", uitval_zin, vgl_kort)),
        regel(
            "uitval_trend",
            1.2,
            lambda: trend_regel(pool_trend(pc_o, u_k, u_n), 5, "Uitval", uitval_zin),
        ),
        regel(
            "rend_vgl",
            1.0,
            lambda: vergelijk_regel(
                W_REND,
                5,
                "Rendement",
                f"Het aandeel met een diploma binnen {rend_kpi} jaar",
                vgl_kort,
            ),
        ),
        regel(
            "rend_trend",
            0.9,
            lambda: trend_regel(
                pool_trend(pc_o, r_k, r_n),
                5,
                "Rendement",
                f"Het aandeel met een diploma binnen {rend_kpi} jaar",
            ),
        ),
        regel(
            "switch_vgl",
            0.7,
            lambda: (
                None
                if is_master
                else vergelijk_regel(W_SW, 3, "Switch", "De switch binnen 1 jaar", vgl_kort)
            ),
        ),
        regel("instroom", 0.8, lambda: instroom_regel(n_coh, L)),
        regel("groep_kloof", 1.0, lambda: groepkloof_regel(groot, POOL_G5)),
    ]
    uitkomsten = [x for x in regels if x is not None]
    uitkomsten.sort(key=lambda x: -x["score"])  # stabiel: gelijke scores houden hun volgorde
    gevuurd = [x["id"] for x in uitkomsten]
    context = [
        c
        for c in (
            context_regel(W_UIT, uitval_label, vgl_kort) if "uitval_vgl" not in gevuurd else None,
            context_regel(W_REND, rend_label, vgl_kort) if "rend_vgl" not in gevuurd else None,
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
    tab_j = JAREN[-10:]

    def tab(pc: dict) -> list[dict]:
        uit = []
        for j in tab_j:
            x = pc[j]
            n = x["n"]
            uit.append(
                {
                    "jaar": j,
                    "n": None if n < MIN_N else n,
                    "uitval": p100(x[u_k], x[u_n]),
                    "switch": None if is_master else p100(x["k_s"], x["n_u"]),
                    "r1": p100(x[f"k_r{rend_k[0]}"], x[f"n_r{rend_k[0]}"]),
                    "r2": p100(x[f"k_r{rend_k[1]}"], x[f"n_r{rend_k[1]}"]),
                    "r3": p100(x[f"k_r{rend_k[2]}"], x[f"n_r{rend_k[2]}"])
                    if len(rend_k) > 2
                    else None,
                    "rh": p100(x["k_rh"], x["n_rh"]) if herinschr else None,
                }
            )
        return uit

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
        "vgl": tab(pc_v),
        "kolommen": kolommen,
        "regels": [
            {
                "id": "uitval_vgl",
                "r": "Uitval wijkt af",
                "d": f"{uitval_label}, laatste 3 cohorten samen, tegen {vgl_kort}",
                "drempel": "5 pp",
                "gewicht": "1,0",
            },
            {
                "id": "uitval_trend",
                "r": "Uitval verandert",
                "d": "laatste 3 cohorten samen tegen de 3 daarvoor",
                "drempel": "5 pp",
                "gewicht": "1,2",
            },
            {
                "id": "rend_vgl",
                "r": "Rendement wijkt af",
                "d": f"{rend_label}, laatste 3 cohorten, tegen {vgl_kort}",
                "drempel": "5 pp",
                "gewicht": "1,0",
            },
            {
                "id": "rend_trend",
                "r": "Rendement verandert",
                "d": "laatste 3 cohorten tegen de 3 daarvoor",
                "drempel": "5 pp",
                "gewicht": "0,9",
            },
            {
                "id": "switch_vgl",
                "r": "Switch wijkt af",
                "d": f"switch binnen 1 jaar (zelfde niveau) tegen {vgl_kort}",
                "drempel": "3 pp",
                "gewicht": "0,7",
            },
            {
                "id": "instroom",
                "r": "Instroom verandert",
                "d": "laatste cohort tegen het gemiddelde van de 3 daarvoor",
                "drempel": "20%",
                "gewicht": "0,8",
            },
            {
                "id": "groep_kloof",
                "r": "Verschil tussen groepen",
                "d": "grootste vaste vergelijking op de groepenpagina",
                "drempel": "10 pp",
                "gewicht": "1,0",
            },
        ],
        "gevuurd": gevuurd,
    }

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
    if not is_master:
        definities.append(
            {
                "t": "Doorstroom",
                "d": "na het bachelordiploma naar een master; telt niet als switch.",
            }
        )
    definities += [
        {"t": "Vergelijking", "d": f"{vgl_lang}."},
        {"t": "Venster", "d": f"laatste waarneembare cohort, plus de laatste {POOL} cohorten samen; altijd met n."},
        {"t": "Privacy", "d": f"groepen en cellen onder {MIN_N} tonen we niet; als één cel uit het totaal af te leiden is, voegen we hem samen."},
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
            "assets": assets,
        },
        "lead": lead,
        "opvallend": opvallend,
        "kerncijfers": kerncijfers,
        "trend": trend,
        "trend_kop": trend_kop,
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
    """Doorstroom van bachelor naar een master bij de instelling (telt niet als switch)."""
    L = inst.L
    master_ins = inst.ins.filter(pl.col("laag") == "master").select(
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

    o, v = dd(coh), dd(vgl)
    if o["n"] < MIN_N:
        return {"leeg": "Te weinig gediplomeerden om doorstroom te tonen."}
    top = [(nm, n) for nm, n in o["naar"] if n >= MIN_N and nm is not None]
    rest = o["direct"] - sum(n for _, n in top)
    if 0 < rest < MIN_N and top:
        top = top[:-1]
        rest = o["direct"] - sum(n for _, n in top)
    if 0 < rest < MIN_N:  # geen zichtbare master meer om erbij te voegen: de rest zelf is een kleine cel
        rest = None
    return {
        "kop": f"{pct(100 * o['direct'] / o['n'])} van de gediplomeerden begint binnen 1 jaar aan een master bij de instelling",
        "direct": 100 * o["direct"] / o["n"],
        "ooit": 100 * o["ooit"] / o["n"],
        "n": o["n"],
        "vgl": 100 * v["direct"] / v["n"] if v["n"] >= MIN_N else None,
        "lijst": [{"naam": zonder_prefix(nm), "n": n} for nm, n in top],
        "rest": rest,
        "noot": (
            f"Eerstejaars van deze opleiding met het bachelordiploma (alle cohorten, n = {nl(o['n'])}). "
            "Direct = masterinschrijving bij de instelling uiterlijk het studiejaar na het diploma; "
            f"ooit: {pct(100 * o['ooit'] / o['n'])}. Masters onder {MIN_N} vallen onder andere."
        ),
    }
