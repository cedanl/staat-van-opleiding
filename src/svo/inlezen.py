"""Het 1CHO-bestand een keer inlezen (alles als tekst, daarna de benodigde kolommen typeren)."""

from __future__ import annotations

from pathlib import Path

import polars as pl

# Waarde van `soort_inschrijving_actuele_instelling` voor de hoofdinschrijving.
HOOFD = "hoofdinschrijving binnen het domein actuele instelling"

# Kolommen die we uit het 1CHO-bestand nodig hebben (zelfde lijst als bereken.R).
KOLOMMEN = [
    "persoonsgebonden_nummer",
    "inschrijvingsjaar",
    "opleidingscode",
    "opleiding_actueel_equivalent",
    "opleidingscode_naam_opleiding",
    "opleidingsvorm",
    "opleidingsfase_actueel",
    "type_hoger_onderwijs_binnen_soort_hoger_onderwijs",
    "soort_hoger_onderwijs",
    "soort_inschrijving_actuele_instelling",
    "verblijfsjaar_actuele_opleiding_instelling",
    "diplomajaar",
    "soort_diploma_instelling",
    "datum_uitschrijving",
    "datum_tekening_diploma",
    "actuele_instelling",
    "geslacht",
    "leeftijd_per_peildatum_1_oktober",
    "indicatie_internationale_student",
    "indicatie_eer_actueel",
    "eerste_jaar_in_het_hoger_onderwijs",
    "hoogste_vooropleiding_voor_het_ho_omschrijving_vooropleiding",
    "gem_eindcijfer_vo_van_de_hoogste_vooropl_voor_het_ho",
    "hoogste_vooropleiding_binnen_het_ho",
    "instelling_van_de_hoogste_vooropl_binnen_het_ho",
    "postcodecijfers_student_op_1_oktober",
]


def _als_int(kolom: str) -> pl.Expr:
    """Zoals R `suppressWarnings(as.integer(x))`: geen getal wordt null, decimalen worden afgekapt."""
    return pl.col(kolom).cast(pl.Float64, strict=False).cast(pl.Int64, strict=False)


def lees_1cho(pad: str | Path) -> pl.DataFrame:
    """Lees een 1CHO-bestand (`;`-gescheiden) een keer in en geef de kolommen met korte namen.

    Alles wordt eerst als tekst gelezen (zoals readr met `.default = "c"`), spaties rondom
    worden weggehaald en "" en "NA" worden null. Daarna worden de gebruikte kolommen getypeerd.
    De kolom `_rij` bewaart de bronvolgorde (nodig om gelijke waarden net als in R te rangschikken).
    """
    ruw = pl.read_csv(
        pad,
        separator=";",
        infer_schema=False,
        columns=KOLOMMEN,
        encoding="utf8-lossy",
        quote_char='"',
    )
    ruw = ruw.with_columns(
        [
            pl.when(pl.col(c).str.strip_chars().is_in(["", "NA"]))
            .then(None)
            .otherwise(pl.col(c).str.strip_chars())
            .alias(c)
            for c in KOLOMMEN
        ]
    )
    return ruw.select(
        pl.col("persoonsgebonden_nummer").alias("pnr"),
        _als_int("inschrijvingsjaar").alias("jaar"),
        pl.col("opleiding_actueel_equivalent").alias("code"),
        pl.col("opleidingscode").alias("ruwe_code"),
        pl.col("opleidingscode_naam_opleiding").alias("naam"),
        pl.col("opleidingsvorm").alias("vorm"),
        pl.col("opleidingsfase_actueel").alias("fase"),
        pl.col("type_hoger_onderwijs_binnen_soort_hoger_onderwijs").alias("niveau"),
        pl.col("soort_hoger_onderwijs").alias("soort"),
        (pl.col("soort_inschrijving_actuele_instelling") == HOOFD).fill_null(False).alias("hoofd"),
        _als_int("verblijfsjaar_actuele_opleiding_instelling").alias("vj_opl"),
        _als_int("diplomajaar").alias("dj"),
        pl.col("soort_diploma_instelling").alias("soort_dipl"),
        pl.col("datum_uitschrijving").str.to_date("%Y%m%d", strict=False).alias("d_uit"),
        pl.col("actuele_instelling").alias("inst"),
        pl.col("geslacht"),
        _als_int("leeftijd_per_peildatum_1_oktober").alias("leeftijd"),
        pl.col("indicatie_internationale_student").alias("int"),
        pl.col("indicatie_eer_actueel").alias("eer"),
        _als_int("eerste_jaar_in_het_hoger_onderwijs").alias("eerste_ho"),
        pl.col("hoogste_vooropleiding_voor_het_ho_omschrijving_vooropleiding").alias("vo_oms"),
        (
            pl.col("gem_eindcijfer_vo_van_de_hoogste_vooropl_voor_het_ho").cast(
                pl.Float64, strict=False
            )
            / 10
        ).alias("eindcijfer"),
        _als_int("hoogste_vooropleiding_binnen_het_ho").alias("ho_voor"),
        pl.col("instelling_van_de_hoogste_vooropl_binnen_het_ho").alias("ho_voor_inst"),
        _als_int("postcodecijfers_student_op_1_oktober").alias("pc4"),
    ).with_row_index("_rij")


def meest_voorkomend(waarden: list) -> str | None:
    """Meest voorkomende waarde, zoals `names(sort(table(x), decreasing = TRUE))[1]` in R.

    Nulls tellen niet mee. Bij een gelijke stand wint de eerste in R's tabelvolgorde
    (locale-sortering van de waarden: hoofdletterongevoelig, kleine letter eerst).
    """
    telling: dict[str, int] = {}
    for w in waarden:
        if w is not None:
            telling[w] = telling.get(w, 0) + 1
    if not telling:
        return None
    return min(telling, key=lambda w: (-telling[w], *r_sorteersleutel(w)))


def r_sorteersleutel(tekst: str) -> tuple:
    """Benadering van R's locale-sortering (English_Netherlands): eerst zonder hoofdletters, dan kleine letter voor hoofdletter."""
    return (tekst.casefold(), tekst.swapcase())


# Verzonnen instellingen van `svo demodata` (geen bestaande BRIN-codes).
DEMO_INSTELLINGEN = {"99DU": "Demo-universiteit", "99DH": "Hogeschool Demo"}


def instelling_naam(inst_code: str | None, is_demo: bool, dec_pad: str | Path | None) -> str:
    """Naam van de instelling: demo, uit een decodeertabel (`instellingscode;naam`), of de code zelf."""
    if is_demo:
        return DEMO_INSTELLINGEN.get(inst_code, f"Demo-instelling ({inst_code})")
    if dec_pad and Path(dec_pad).exists():
        dec = pl.read_csv(dec_pad, separator=";", infer_schema=False)
        if {"instellingscode", "naam"} <= set(dec.columns):
            treffer = dec.filter(pl.col("instellingscode") == inst_code)["naam"].to_list()
            if treffer and treffer[0] is not None:
                return treffer[0]
    return f"Instelling {inst_code}"
