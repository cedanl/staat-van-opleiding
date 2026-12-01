"""Studielasttabel verversen uit DUO Open Onderwijsdata (CKAN), vervangt `ververs_studielast.R`.

Bron: dataset "Overzicht Erkenningen ho" (`overzicht-erkenningen-ho`), CC-BY 4.0. Per CROHO-code
(`ERKENDEOPLEIDINGSCODE`) het niveau, de vorm, de studielast en de geldigheidsperiode. Draait niet
automatisch bij het renderen: de factsheet moet offline werken.
"""

from __future__ import annotations

import csv
import json
import tempfile
import urllib.request
from collections.abc import Iterable
from pathlib import Path

from .studielast import STANDAARD_PAD

API = "https://onderwijsdata.duo.nl/api/3/action/package_show?id=overzicht-erkenningen-ho"
NODIG = [
    "ERKENDEOPLEIDINGSCODE",
    "NIVEAU",
    "VORM",
    "STUDIELAST",
    "STUDIELASTEENHEID",
    "BEGINDATUM_RECORD",
    "EINDDATUM_RECORD",
]
NIVEAUS = {"HBO-AD", "HBO-BA", "HBO-MA", "WO-BA", "WO-MA"}
KOLOMMEN = ["code", "niveau", "vorm", "studielast", "eenheid", "begindatum", "einddatum"]
OPEN_EINDE = "9999-12-31"


def vind_csv_url(meta: dict) -> str:
    """Eerste resource-URL die op .csv eindigt in het CKAN-antwoord (`package_show`)."""
    for res in meta["result"]["resources"]:
        if str(res.get("url", "")).lower().endswith(".csv"):
            return res["url"]
    raise ValueError(f"Geen CSV-resource gevonden in {API}")


def _als_int(x: str) -> int | None:
    try:
        return int(x.strip())
    except ValueError:
        return None


def maak_uittreksel(rijen: Iterable[dict]) -> list[dict]:
    """Filter en voeg samen zoals het R-script: records met dezelfde studielast worden een periode."""
    rijen = list(rijen)
    if rijen and not set(NODIG) <= set(rijen[0]):
        raise ValueError("Onverwachte kolommen in de DUO-tabel")
    uniek: dict[tuple, None] = {}
    for x in rijen:
        studielast = _als_int(x["STUDIELAST"])
        niveau = x["NIVEAU"]
        if niveau not in NIVEAUS or studielast is None:
            continue
        sleutel = (
            x["ERKENDEOPLEIDINGSCODE"],
            niveau,
            x["VORM"].lower(),
            studielast,
            x["STUDIELASTEENHEID"],
            x["BEGINDATUM_RECORD"],
            x["EINDDATUM_RECORD"] or OPEN_EINDE,
        )
        uniek[sleutel] = None
    groepen: dict[tuple, list[str]] = {}
    for code, niveau, vorm, sl, eenheid, begin, eind in uniek:
        g = groepen.setdefault((code, niveau, vorm, sl, eenheid), [begin, eind])
        g[0], g[1] = min(g[0], begin), max(g[1], eind)
    uit = [
        dict(zip(KOLOMMEN, (*k, begin, "" if eind == OPEN_EINDE else eind), strict=True))
        for k, (begin, eind) in groepen.items()
    ]
    # C-volgorde als dplyr; bij gelijke (code, vorm, begin) de groepsvolgorde van summarise
    uit.sort(
        key=lambda r: (
            r["code"], r["vorm"], r["begindatum"], r["niveau"], r["studielast"], r["eenheid"]
        )
    )
    return uit


def schrijf_uittreksel(uit: list[dict], pad: str | Path) -> Path:
    """Schrijf als `write.csv`: tekst tussen aanhalingstekens, studielast als getal."""
    pad = Path(pad)
    pad.parent.mkdir(parents=True, exist_ok=True)
    with open(pad, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_NONNUMERIC, lineterminator="\n")
        w.writerow(KOLOMMEN)
        for r in uit:
            w.writerow([r[k] for k in KOLOMMEN])
    return pad


def lees_bron(pad: str | Path) -> list[dict]:
    with open(pad, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _haal(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "svo"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def ververs_studielast(bron: str | Path | None = None, uit: str | Path | None = None) -> Path:
    """Download (of lees `bron`) en schrijf `src/svo/data/studielast_croho.csv`.

    Zonder `uit` schrijven we naar het bronbestand in de repo; dat kan alleen bij een
    editable installatie (`uv sync`). Bij een geinstalleerd pakket is `--uit` verplicht.
    """
    if uit:
        uit = Path(uit)
    elif (Path(__file__).resolve().parents[2] / "pyproject.toml").exists():
        uit = Path(str(STANDAARD_PAD))
    else:
        raise ValueError("Geef --uit op: het pakket is niet editable geinstalleerd.")
    if bron and Path(bron).exists():
        rijen = lees_bron(bron)
    else:
        url = vind_csv_url(json.loads(_haal(API)))
        print(f"Download: {url}")
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t) / "bron.csv"
            tmp.write_bytes(_haal(url))
            rijen = lees_bron(tmp)
    resultaat = maak_uittreksel(rijen)
    schrijf_uittreksel(resultaat, uit)
    codes = len({r["code"] for r in resultaat})
    print(f"Geschreven: {uit} ({len(resultaat)} regels, {codes} codes)")
    return uit
