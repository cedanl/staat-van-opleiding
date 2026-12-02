"""Definities: cohort, uitkomst per student (status, uitval, switch, rendement) en cohortreeksen.

Bewuste afwijkingen van de package-definities (zie README):
  - cohort = eerstejaars-OPLEIDING (hoofdinschrijving, verblijfsjaar opleiding = 1, geen schakelprogramma)
  - uitval = vaste horizon (niet ingeschreven op 1 oktober van jaar 2 en geen diploma)
  - rendement waarneembaar als instroomjaar + k <= laatste jaar in de data
  - switch = zelfde niveau; bachelor -> master is doorstroom

De functies werken op polars-frames; de uitkomsten per cohortjaar zijn gewone dicts.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import polars as pl

from .inlezen import instelling_naam, lees_1cho, meest_voorkomend
from .opmaak import nl
from .studielast import (
    MASTERS,
    NOMINAAL_JAREN,
    Studielast,
    lees_studielast,
    studielast_op,
    voeg_type_toe,
)
from .vooropleiding import categoriseer_vooropleiding

MIN_N = 10  # privacy: groepen en cellen kleiner dan dit tonen we niet
STATUSSEN = [
    "Diploma eigen opleiding",
    "Diploma elders (zelfde niveau)",
    "Nog bezig",
    "Switch",
    "Ander niveau",
    "Uitval",
]
TYPE_LABEL = {
    "ad": "Associate degree",
    "hbo_ba": "Bachelor (hbo)",
    "wo_ba": "Bachelor (wo)",
    "wo_ma": "Master (wo)",
    "hbo_ma": "Master (hbo)",
}
TYPE_MV = {
    "ad": "Ad's",
    "hbo_ba": "hbo-bachelors",
    "wo_ba": "wo-bachelors",
    "wo_ma": "wo-masters",
    "hbo_ma": "hbo-masters",
}


# ---- instelling: alles wat voor alle opleidingen gelijk is, een keer berekend --------------------
@dataclass
class Instelling:
    r: pl.DataFrame  # alle inschrijvingen, met type, nom en laag
    L: int  # laatste studiejaar in de data (peildatum 1 oktober L)
    inst_code: str | None
    inst_naam: str
    is_demo: bool
    sl: dict
    ins: pl.DataFrame  # alle inschrijvingen bij de instelling (pnr, jaar, code, laag)
    dipl: pl.DataFrame  # eerste diplomajaar per (pnr, code, niveau van het diploma)
    coh_alle: pl.DataFrame  # alle eerstejaars-opleiding-cohorten
    naam_van: dict  # opleidingscode -> eerste naam in de bron


def maak_dipl(r: pl.DataFrame) -> pl.DataFrame:
    """Diploma's: eerste diplomajaar per student, opleiding en niveau (bachelor of master)."""
    return (
        r.filter(
            pl.col("dj").is_not_null(),
            pl.col("dj") > 0,
            pl.col("soort_dipl").str.contains("diploma"),
        )
        .with_columns(
            pl.when(pl.col("soort_dipl").str.contains("master"))
            .then(pl.lit("master"))
            .otherwise(pl.lit("bachelor"))
            .alias("dlaag")
        )
        .group_by("pnr", "code", "dlaag")
        .agg(pl.col("dj").min())
        .sort("pnr", "code", "dlaag", nulls_last=True)
    )


def maak_cohort(d: pl.DataFrame) -> pl.DataFrame:
    """Eerstejaars-opleiding: hoofdinschrijving, verblijfsjaar opleiding 1, geen schakelprogramma.

    Een student telt een keer per opleidingscode (de vroegste inschrijving).
    """
    return (
        d.filter(pl.col("hoofd"), pl.col("vj_opl") == 1, pl.col("fase") != "schakelprogramma")
        .sort("jaar", nulls_last=True, maintain_order=True)
        .unique(subset=["pnr", "code"], keep="first", maintain_order=True)
    )


def bereid_instelling(
    r: pl.DataFrame,
    sl: dict | None = None,
    is_demo: bool = False,
    dec_pad: str | Path | None = None,
) -> Instelling:
    """Alles wat voor alle opleidingen van een instelling gelijk is."""
    sl = sl if sl is not None else lees_studielast()
    L = int(r["jaar"].max())
    inst_code = meest_voorkomend(r["inst"].to_list())
    r = voeg_type_toe(r, sl, L)
    ins = r.select("pnr", "jaar", "code", "laag").unique(maintain_order=True).with_row_index("_i")
    coh_alle = maak_cohort(r.filter(pl.col("type") != "uitsluiten"))
    naam_van: dict = {}
    for code, naam in zip(r["code"], r["naam"], strict=True):
        naam_van.setdefault(code, naam)
    return Instelling(
        r=r,
        L=L,
        inst_code=inst_code,
        inst_naam=instelling_naam(inst_code, is_demo, dec_pad),
        is_demo=is_demo,
        sl=sl,
        ins=ins,
        dipl=maak_dipl(r),
        coh_alle=coh_alle,
        naam_van=naam_van,
    )


def lees_instelling(
    pad: str | Path, studielast: str | Path | None = None, dec_pad: str | Path | None = None
) -> Instelling:
    """Lees een 1CHO-bestand een keer in en bereid de instelling voor."""
    is_demo = "demo" in Path(pad).name.lower()
    return bereid_instelling(
        lees_1cho(pad), lees_studielast(studielast), is_demo=is_demo, dec_pad=dec_pad
    )


# ---- een opleiding: type, vorm, nominale duur en de cohorten ----------------------------------------
@dataclass
class Opleiding:
    naam: str
    code: str
    ruwe_codes: list[str]
    type: str
    laag: str  # "bachelor" of "master"
    is_master: bool
    vorm: str
    vormen: list[tuple[str, int]]  # (vorm, aantal eerstejaars), meeste eerst
    slx: Studielast | None
    nom_exact: float
    nom: int  # nominale duur in hele studiejaren
    nom_tekst: str
    nom_noot: str
    rend_k: list[int]
    rend_kpi: int
    herinschr: bool
    horizon: int  # status op nominaal + 1
    vgl_kort: str  # "alle wo-bachelors van <instelling>"
    vgl_lang: str
    vgl_type: str  # "alle wo-bachelors": de vergelijkingsgroep zonder instelling, voor smalle plekken
    coh: pl.DataFrame = field(repr=False, default=None)
    vgl: pl.DataFrame = field(repr=False, default=None)

    @property
    def nominaal_gevonden(self) -> bool:
        return self.slx is not None


def kies_opleiding(inst: Instelling, naam: str, vorm: str | None = None) -> Opleiding:
    """Bepaal type, vorm en nominale duur van een opleiding (nog zonder uitkomsten per student)."""
    r, L = inst.r, inst.L
    if naam not in set(r["naam"].drop_nulls().to_list()):
        raise ValueError(f"Opleiding niet gevonden in het 1CHO-bestand: {naam}")
    eigen = r.filter(pl.col("naam") == naam)
    code = meest_voorkomend(eigen["code"].to_list())
    ruwe = sorted(set(r.filter(pl.col("code") == code)["ruwe_code"].drop_nulls().to_list()))
    typ = meest_voorkomend(r.filter(pl.col("code") == code)["type"].to_list())
    if typ == "uitsluiten":
        raise ValueError(f"Opleidingstype niet ondersteund: {naam}")
    is_master = typ in MASTERS
    laag = "master" if is_master else "bachelor"

    vormen_df = (
        inst.coh_alle.filter(pl.col("code") == code)
        .group_by("vorm")
        .len()
        .sort("vorm", nulls_last=True)
        .sort("len", descending=True, maintain_order=True)
    )
    vormen = list(zip(vormen_df["vorm"].to_list(), vormen_df["len"].to_list(), strict=True))
    if vorm is None:
        if not vormen:
            raise ValueError(f"Geen eerstejaars gevonden voor {naam}")
        vorm = vormen[0][0]
    elif vorm not in {v for v, _ in vormen}:
        bekend = ", ".join(f"{v} ({n})" for v, n in vormen) or "geen"
        raise ValueError(f"Geen eerstejaars in vorm {vorm} voor {naam}; wel: {bekend}")

    slx = studielast_op(inst.sl, code, vorm, L)
    nom_exact = slx.jaren if slx else float(NOMINAAL_JAREN[typ])
    nom = math.ceil(nom_exact - 1e-9)
    if abs(nom_exact - round(nom_exact)) < 1e-9:
        nom_tekst = f"{round(nom_exact)} jaar"
    else:
        nom_tekst = f"{nl(nom_exact, 1)} jaar"
    if slx:
        nom_noot = f"Nominale duur: {slx.ects} EC = {nom_tekst} (DUO, Overzicht Erkenningen ho)."
    else:
        nom_noot = f"Nominale duur niet gevonden in de DUO-tabel; aangenomen {nom_tekst}."
    # rendementsvensters per type (KPI = tweede); de master gebruikt nominaal en nominaal + 1
    rend_k = {"ad": [2, 3, 4], "hbo_ba": [4, 5, 8], "wo_ba": [3, 4, 5]}.get(typ, [nom, nom + 1])
    rend_kpi = nom + 1 if is_master else rend_k[1]
    opl = Opleiding(
        naam=naam,
        code=code,
        ruwe_codes=ruwe,
        type=typ,
        laag=laag,
        is_master=is_master,
        vorm=vorm,
        vormen=vormen,
        slx=slx,
        nom_exact=nom_exact,
        nom=nom,
        nom_tekst=nom_tekst,
        nom_noot=nom_noot,
        rend_k=rend_k,
        rend_kpi=rend_kpi,
        herinschr=typ in ("wo_ba", "hbo_ba"),
        horizon=nom + 1,
        vgl_kort=f"alle {TYPE_MV[typ]} van {inst.inst_naam}",
        vgl_type=f"alle {TYPE_MV[typ]}",
        vgl_lang=f"alle {TYPE_MV[typ]} van {inst.inst_naam} ({vorm}), zonder deze opleiding",
    )
    ca = inst.coh_alle
    opl.coh = ca.filter(pl.col("code") == code, pl.col("vorm") == vorm)
    # vergelijkingsgroep: zelfde type, zelfde nominale duur, zelfde vorm, de opleiding zelf niet
    opl.vgl = ca.filter(
        pl.col("type") == typ,
        pl.col("vorm") == vorm,
        pl.col("code") != code,
        (pl.col("nom") - 1e-9).ceil() == nom,
    )
    return opl


# ---- uitkomsten per student -----------------------------------------------------------------------------------
def status_op(inst: Instelling, c0: pl.DataFrame, k: int) -> pl.DataFrame:
    """Status van elke student uit een cohort aan het begin van studiejaar jaar + k.

    Er tellen inschrijvingen op 1 oktober van jaar + k en diploma's behaald vanaf jaar t/m jaar + k - 1.
    Volgorde van de status: diploma eigen opleiding, diploma elders (zelfde niveau),
    nog bezig, switch (zelfde niveau), ander niveau, uitval.
    """
    c = c0.select(
        "pnr", "jaar", pl.col("code").alias("ecode"), pl.col("laag").alias("elaag")
    ).with_columns((pl.col("jaar") + k).alias("peil"))
    i = (
        c.join(inst.ins, left_on=["pnr", "peil"], right_on=["pnr", "jaar"], how="inner")
        .group_by("pnr", "ecode")
        .agg(
            in_eigen=(pl.col("code") == pl.col("ecode")).any(),
            in_zelfde=(
                (pl.col("code") != pl.col("ecode")) & (pl.col("laag") == pl.col("elaag"))
            ).any(),
            in_ander=((pl.col("laag") != pl.col("elaag")) & (pl.col("laag") != "anders")).any(),
        )
    )
    d = (
        c.join(inst.dipl, on="pnr", how="inner")
        # alleen diploma's behaald na de start van het cohort: een eerder diploma (Ad voor de bachelor,
        # bachelor voor de master) is geen uitkomst van deze opleiding
        .filter(pl.col("dj") >= pl.col("jaar"), pl.col("dj") <= pl.col("jaar") + k - 1)
        .group_by("pnr", "ecode")
        .agg(
            d_eigen=(
                (pl.col("code") == pl.col("ecode")) & (pl.col("dlaag") == pl.col("elaag"))
            ).any(),
            d_elders=(
                (pl.col("code") != pl.col("ecode")) & (pl.col("dlaag") == pl.col("elaag"))
            ).any(),
            d_ander=(pl.col("dlaag") != pl.col("elaag")).any(),
        )
    )
    onwaar = ["in_eigen", "in_zelfde", "in_ander", "d_eigen", "d_elders", "d_ander"]
    return (
        c.join(i, on=["pnr", "ecode"], how="left", nulls_equal=True)
        .join(d, on=["pnr", "ecode"], how="left", nulls_equal=True)
        .with_columns(pl.col(onwaar).fill_null(False))
        .with_columns(
            (pl.col("peil") <= inst.L).alias("waarneembaar"),
            pl.when(pl.col("d_eigen"))
            .then(pl.lit(STATUSSEN[0]))
            .when(pl.col("d_elders"))
            .then(pl.lit(STATUSSEN[1]))
            .when(pl.col("in_eigen"))
            .then(pl.lit(STATUSSEN[2]))
            .when(pl.col("in_zelfde"))
            .then(pl.lit(STATUSSEN[3]))
            .when(pl.col("in_ander") | pl.col("d_ander"))
            .then(pl.lit(STATUSSEN[4]))
            .otherwise(pl.lit(STATUSSEN[5]))
            .alias("status"),
        )
        .select("pnr", "jaar", pl.col("ecode").alias("code"), "status", "waarneembaar")
    )


def verrijk(inst: Instelling, c0: pl.DataFrame, horizon: int) -> pl.DataFrame:
    """Voeg per student de uitkomsten toe.

    Status na 1 jaar (st1) en op de horizon (sth), diplomajaren (dj_zelfde, dj_eigen), uitval,
    switch, herinschrijver en de kenmerken voor de groepen (vooropleiding, herkomst, ervaring).
    """
    s1 = status_op(inst, c0, 1).select(
        "pnr", "jaar", "code", pl.col("status").alias("st1"), pl.col("waarneembaar").alias("obs1")
    )
    sh = status_op(inst, c0, horizon).select(
        "pnr", "jaar", "code", pl.col("status").alias("sth"), pl.col("waarneembaar").alias("obsh")
    )
    out = c0.join(s1, on=["pnr", "jaar", "code"], how="left").join(
        sh, on=["pnr", "jaar", "code"], how="left"
    )
    # diploma zelfde niveau bij de instelling (dj_zelfde) en in de eigen opleiding (dj_eigen)
    dz = (
        c0.select("pnr", "jaar", "code", "laag")
        .join(inst.dipl.rename({"code": "dcode"}), on="pnr", how="inner")
        .filter(pl.col("dlaag") == pl.col("laag"), pl.col("dj") >= pl.col("jaar"))
        .group_by("pnr", "jaar", "code")
        .agg(pl.col("dj").min().alias("dj_zelfde"))
    )
    de = (
        c0.select("pnr", "jaar", "code", "laag")
        .join(inst.dipl, on=["pnr", "code"], how="inner")
        .filter(pl.col("dlaag") == pl.col("laag"), pl.col("dj") >= pl.col("jaar"))
        .group_by("pnr", "jaar", "code")
        .agg(pl.col("dj").min().alias("dj_eigen"))
    )
    voorop = categoriseer_vooropleiding(pl.col("vo_oms"))
    return (
        out.join(dz, on=["pnr", "jaar", "code"], how="left")
        .join(de, on=["pnr", "jaar", "code"], how="left")
        .with_columns(
            (pl.col("st1") == "Uitval").alias("uitval1"),
            (pl.col("st1") == "Switch").alias("switch1"),
            (pl.col("obs1") & pl.col("st1").is_in(["Nog bezig", "Diploma eigen opleiding"])).alias(
                "herinschr"
            ),
            voorop.alias("voorop"),
        )
        .with_columns(
            pl.when(pl.col("voorop").is_in(["havo", "vwo"]))
            .then(pl.lit("havo/vwo"))
            .when(pl.col("voorop") == "mbo")
            .then(pl.lit("mbo"))
            .otherwise(pl.lit("overig"))
            .alias("vo_groep"),
            pl.when(pl.col("int") == "internationale student")
            .then(pl.lit("internationaal"))
            .when(pl.col("int").is_not_null())
            .then(pl.lit("Nederlands"))
            .alias("int_lab"),
            pl.when(pl.col("eerste_ho").is_null())
            .then(pl.lit("onbekend"))
            .when(pl.col("eerste_ho") == pl.col("jaar"))
            .then(pl.lit("nieuw in het ho"))
            .otherwise(pl.lit("eerder in het ho"))
            .alias("nieuw_ho"),
        )
    )


def rend(d: pl.DataFrame, k: int, L: int, alleen_herinschr: bool = False) -> pl.DataFrame:
    """Rendement binnen k jaar: diploma (zelfde niveau, bij de instelling) uiterlijk in jaar + k - 1.

    Alleen cohorten die waarneembaar zijn (jaar + k <= L); optioneel alleen de herinschrijvers.
    """
    d = d.filter(pl.col("jaar") + k <= L)
    if alleen_herinschr:
        d = d.filter(pl.col("herinschr"))
    return d.with_columns(
        (pl.col("dj_zelfde").is_not_null() & (pl.col("dj_zelfde") <= pl.col("jaar") + k - 1)).alias(
            "ok"
        )
    )


# ---- cohortreeksen ------------------------------------------------------------------------------------------------
def per_cohort(
    d: pl.DataFrame, jaren: list[int], L: int, rend_k: list[int], herinschr: bool, rend_kpi: int
) -> dict[int, dict]:
    """Tellers per instroomjaar.

    n; uitval en switch (n_u, k_u, k_s); uitval op de horizon (n_h, k_h); rendement per venster
    (n_r{k}, k_r{k}) en rendement van herinschrijvers (n_rh, k_rh).
    Ontbrekend (nog niet waarneembaar) is None.
    """
    pc: dict[int, dict] = {}
    for j in jaren:
        pc[j] = {"jaar": j, "n": 0, "n_u": None, "k_u": None, "k_s": None, "n_h": None, "k_h": None}
        for k in rend_k:
            pc[j][f"n_r{k}"] = None
            pc[j][f"k_r{k}"] = None
        if herinschr:
            pc[j]["n_rh"] = None
            pc[j]["k_rh"] = None

    def vul(df: pl.DataFrame, namen: dict[str, str]) -> None:
        for rij in df.iter_rows(named=True):
            if rij["jaar"] in pc:
                for bron, doel in namen.items():
                    pc[rij["jaar"]][doel] = rij[bron]

    vul(d.group_by("jaar").agg(pl.len().alias("n")), {"n": "n"})
    vul(
        d.filter(pl.col("obs1"))
        .group_by("jaar")
        .agg(
            pl.len().alias("n_u"),
            pl.col("uitval1").sum().alias("k_u"),
            pl.col("switch1").sum().alias("k_s"),
        ),
        {"n_u": "n_u", "k_u": "k_u", "k_s": "k_s"},
    )
    vul(
        d.filter(pl.col("obsh"))
        .group_by("jaar")
        .agg(pl.len().alias("n_h"), (pl.col("sth") == "Uitval").sum().alias("k_h")),
        {"n_h": "n_h", "k_h": "k_h"},
    )
    for k in rend_k:
        vul(
            rend(d, k, L).group_by("jaar").agg(pl.len().alias("n"), pl.col("ok").sum().alias("ok")),
            {"n": f"n_r{k}", "ok": f"k_r{k}"},
        )
    if herinschr:
        vul(
            rend(d, rend_kpi, L, True)
            .group_by("jaar")
            .agg(pl.len().alias("n"), pl.col("ok").sum().alias("ok")),
            {"n": "n_rh", "ok": "k_rh"},
        )
    return pc


def verrijk_opleiding(inst: Instelling, opl: Opleiding) -> Opleiding:
    """Bereken de uitkomsten per student voor het cohort en de vergelijkingsgroep."""
    opl.coh = verrijk(inst, opl.coh, opl.horizon)
    opl.vgl = verrijk(inst, opl.vgl, opl.horizon)
    return opl
