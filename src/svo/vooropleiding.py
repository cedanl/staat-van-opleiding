"""Hulpobjecten uit het R-package staat1cho, overgenomen zodat R niet meer nodig is.

Bron: cedanl/staat-van-onderwijsinstelling, bestand R/utils.R
(`categoriseer_vooropleiding()` en `ONBEKENDE_POSTCODES`, daar niet geexporteerd).
"""

from __future__ import annotations

import polars as pl

# Postcodecijfers die DUO gebruikt voor "onbekend" (R: ONBEKENDE_POSTCODES).
ONBEKENDE_POSTCODES: tuple[int, ...] = (10, 20, 30, 40)

# Volgorde van de hoofdcategorieen (R: VOOROPLEIDING_NIVEAUS).
VOOROPLEIDING_NIVEAUS: tuple[str, ...] = (
    "havo",
    "vwo",
    "mbo",
    "ho",
    "buitenlands",
    "overig",
    "onbekend",
)


def categoriseer_vooropleiding(omschrijving: pl.Expr) -> pl.Expr:
    """Vat de DUO-omschrijving van de hoogste vooropleiding voor het ho samen tot een hoofdcategorie.

    De omschrijvingen beginnen met de soort ("havo profiel economie & maatschappij",
    "mbo techniek niveau 4"); vmbo, vbo, toelatingsexamens en beschikkingen vallen onder "overig".
    Zelfde volgorde van regels als `categoriseer_vooropleiding()` in staat1cho.
    """
    x = omschrijving.cast(pl.String).str.strip_chars().str.to_lowercase()
    return (
        pl.when(x.is_null() | (x == "") | x.str.contains("onbekend"))
        .then(pl.lit("onbekend"))
        .when(x.str.contains("^havo"))
        .then(pl.lit("havo"))
        .when(x.str.contains("^vwo"))
        .then(pl.lit("vwo"))
        .when(x.str.contains("^mbo"))
        .then(pl.lit("mbo"))
        .when(x.str.contains("^(hbo|wo)-"))
        .then(pl.lit("ho"))
        .when(x.str.contains("buitenlands"))
        .then(pl.lit("buitenlands"))
        .otherwise(pl.lit("overig"))
    )
