"""Opleidingstype en nominale duur, uit de DUO-tabel "Overzicht Erkenningen ho".

`src/svo/data/studielast_croho.csv` (package-data, CC-BY 4.0) wordt ververst met `svo ververs-studielast`.
Per code en vorm geldt het record dat loopt op 1 september van het peiljaar
(begindatum <= datum < einddatum); is er geen geldig record, dan het meest recente.
"""

from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

import polars as pl

# Standaard nominale duur (jaren) per type als de code niet in de DUO-tabel staat.
MASTER_NOMINAAL_STANDAARD_JAREN = 3
NOMINAAL_JAREN = {
    "ad": 2,
    "hbo_ba": 4,
    "wo_ba": 3,
    "wo_ma": MASTER_NOMINAAL_STANDAARD_JAREN,
    "hbo_ma": MASTER_NOMINAAL_STANDAARD_JAREN,
}
# Niveau in de DUO-tabel -> opleidingstype.
NIVEAU_TYPE = {
    "HBO-AD": "ad",
    "HBO-BA": "hbo_ba",
    "WO-BA": "wo_ba",
    "HBO-MA": "hbo_ma",
    "WO-MA": "wo_ma",
}
MASTERS = ("wo_ma", "hbo_ma")

STANDAARD_PAD = resources.files("svo") / "data" / "studielast_croho.csv"


@dataclass(frozen=True)
class Studielast:
    ects: int
    jaren: float
    niveau: str
    type: str | None


def lees_studielast(pad: str | Path | None = None) -> dict[str, list[dict]]:
    """Lees de DUO-tabel als dict `code -> records` (in bronvolgorde)."""
    bron = Path(pad) if pad else STANDAARD_PAD
    uit: dict[str, list[dict]] = {}
    with bron.open(encoding="utf-8", newline="") as f:
        for rij in csv.DictReader(f):
            uit.setdefault(rij["code"], []).append(
                {
                    "vorm": rij["vorm"],
                    "niveau": rij["niveau"],
                    "studielast": int(rij["studielast"]),
                    "begin": dt.date.fromisoformat(rij["begindatum"]),
                    "eind": (
                        dt.date.fromisoformat(rij["einddatum"])
                        if rij["einddatum"]
                        else dt.date(9999, 12, 31)
                    ),
                }
            )
    return uit


def studielast_op(sl: dict[str, list[dict]], code, vorm, jaar: int) -> Studielast | None:
    """Studielast van `code` in `vorm`, geldig op 1 september van `jaar` (R: `studielast_op`)."""
    x = sl.get(code) if code is not None else None
    if not x:
        return None
    if any(rec["vorm"] == vorm for rec in x):
        x = [rec for rec in x if rec["vorm"] == vorm]
    d = dt.date(jaar, 9, 1)
    g = [rec for rec in x if rec["begin"] <= d < rec["eind"]] or x
    # nieuwste begindatum eerst; bij gelijke begindatum de eerste in de bron (stabiele sortering)
    rec = max(g, key=lambda q: q["begin"])  # bij gelijke begindatum de eerste
    return Studielast(
        ects=rec["studielast"],
        jaren=rec["studielast"] / 60,
        niveau=rec["niveau"],
        type=NIVEAU_TYPE.get(rec["niveau"]),
    )


def type_uit_1cho() -> pl.Expr:
    """Opleidingstype uit de 1CHO-kolommen niveau, soort en naam (R: `bepaal_type`)."""
    niv, soort, naam = pl.col("niveau"), pl.col("soort"), pl.col("naam")

    def bevat(kol: pl.Expr, patroon: str, hoofdletterongevoelig: bool = False) -> pl.Expr:
        p = ("(?i)" if hoofdletterongevoelig else "") + patroon
        return kol.str.contains(p).fill_null(False)  # grepl op NA geeft FALSE

    return (
        pl.when(bevat(niv, "associate", True) | bevat(naam, "^Ad "))
        .then(pl.lit("ad"))
        .when(bevat(niv, "^bachelor") & bevat(soort, "beroeps"))
        .then(pl.lit("hbo_ba"))
        .when(bevat(niv, "^bachelor"))
        .then(pl.lit("wo_ba"))
        .when(bevat(niv, "^master") & bevat(soort, "beroeps"))
        .then(pl.lit("hbo_ma"))
        .when(bevat(niv, "^master"))
        .then(pl.lit("wo_ma"))
        .otherwise(pl.lit("uitsluiten"))
    )


def voeg_type_toe(r: pl.DataFrame, sl: dict[str, list[dict]], laatste_jaar: int) -> pl.DataFrame:
    """Voeg `type`, `nom` (nominale duur, jaren) en `laag` (bachelor/master/anders) toe.

    Het type per (code, vorm) komt uit de DUO-tabel als de code daar staat (betere bron),
    anders uit 1CHO. Voor de studielast telt de eerste rij per (code, vorm) en het laatste jaar.
    """
    eerste = r.unique(subset=["code", "vorm"], keep="first", maintain_order=True)
    rijen = []
    for code, vorm in zip(eerste["code"], eerste["vorm"], strict=True):
        s = studielast_op(sl, code, vorm, laatste_jaar)
        rijen.append(
            {
                "code": code,
                "vorm": vorm,
                "type_duo": s.type if s else None,
                "nom_duo": s.jaren if s else None,
            }
        )
    codes_type = pl.DataFrame(
        rijen,
        schema={
            "code": pl.String,
            "vorm": pl.String,
            "type_duo": pl.String,
            "nom_duo": pl.Float64,
        },
    )
    nominaal = pl.DataFrame(
        {"type": list(NOMINAAL_JAREN), "nom_std": [float(v) for v in NOMINAAL_JAREN.values()]}
    )
    return (
        r.join(codes_type, on=["code", "vorm"], how="left", nulls_equal=True)
        .with_columns(pl.coalesce("type_duo", type_uit_1cho()).alias("type"))
        .join(nominaal, on="type", how="left")
        .with_columns(
            pl.coalesce("nom_duo", "nom_std").alias("nom"),
            pl.when(pl.col("type").is_in(MASTERS))
            .then(pl.lit("master"))
            .when(pl.col("type") == "uitsluiten")
            .then(pl.lit("anders"))
            .otherwise(pl.lit("bachelor"))
            .alias("laag"),
        )
        .drop("type_duo", "nom_duo", "nom_std")
        .sort("_rij")
    )
