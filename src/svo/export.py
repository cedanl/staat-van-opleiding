"""Wegschrijven: JSON per opleiding en `data.js` (`window.D = ...;`) voor het bestaande template."""

from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path


def slug(naam: str) -> str:
    """Bestandsnaam uit een opleidingsnaam, zoals in het oude render.sh (kleine letters, rest wordt een streepje)."""
    s = re.sub(r"[^a-z0-9]+", "-", re.sub(r"[A-Z]", lambda m: m.group().lower(), naam))
    return s.strip("-")


def _schoon(x):
    """Maak de waarden JSON-klaar zoals jsonlite met `na = "null", digits = 6`.

    Ontbrekend (None, NaN, oneindig) wordt null; getallen worden op 6 decimalen afgerond en
    heeltallige getallen als geheel getal geschreven.
    """
    if isinstance(x, dict):
        return {k: _schoon(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_schoon(v) for v in x]
    if isinstance(x, bool) or x is None or isinstance(x, str):
        return x
    if isinstance(x, float):
        if math.isnan(x) or math.isinf(x):
            return None
        r = round(x, 6)
        return int(r) if r == int(r) and abs(r) < 1e15 else r
    return x


def _klein(n, min_n: int) -> bool:
    return n is not None and not isinstance(n, bool) and n < min_n


def verberg_kleine_n(D: dict) -> dict:
    """Kopie van `D` zonder aantallen onder `min_n` op plekken die het template verbergt.

    Het template toont daar "minder dan 10" of niets. Een aantal onder `min_n` wordt null; waar
    het template de reden nodig heeft (route, groepen) staat al een vlag `klein` in het model.
    Het aandeel van een verborgen tegel of staaf gaat ook weg: n is er anders uit terug te rekenen.
    Cohortgroottes van de eigen opleiding in de cover (`spark`, `waarde`) blijven staan, die
    toont het template zelf.
    """
    if "min_n" not in D.get("meta", {}):  # geen factsheet-model (bijv. een testdictionary)
        return D
    D = copy.deepcopy(D)
    m = D["meta"]["min_n"]

    def nul(rij: dict, *sleutels: str) -> None:
        for k in sleutels:
            if _klein(rij.get(k), m):
                rij[k] = None

    for k in D["kerncijfers"]:
        nul(k, "n3", "nv3")
    for t in D["trend"].values():
        if isinstance(t, dict):
            for r in t["opl"] + t["vgl"]:
                nul(r, "n")
    for r in D["instroom"]["volume"]:
        nul(r, "n")
    for t in D["instroom"]["tegels"]:
        if not t["zichtbaar"]:
            t.update(n=None, aandeel=None)
    if D["eerste"]:
        e = D["eerste"]
        for sleutel in ("uitval", "switch"):
            for r in e[sleutel]["opl"] + e[sleutel]["vgl"]:
                nul(r, "n")
        for r in e["route"]:
            nul(r, "n")
        nul(e, "n_uitv")
    s = D["succes"]
    for r in s["status"]:
        nul(r, "n")
    for t in s["rend"]:
        for r in t["opl"] + t["vgl"]:
            nul(r, "n")
    for q in s["duur"]:
        if not q["toon"]:
            q.update(n=None, aandeel=None)
    for g in D["groepen"]["groepen"]:
        for q in g["groepen"]:
            if not q["toon"]:
                q.update(n=None, aandeel=None)
        nul(g["contrast"], "na", "nb")
    return D


def naar_json(D: dict) -> str:
    return json.dumps(_schoon(verberg_kleine_n(D)), ensure_ascii=False, indent=2)


def schrijf_json(D: dict, pad: str | Path) -> Path:
    pad = Path(pad)
    pad.parent.mkdir(parents=True, exist_ok=True)
    pad.write_text(naar_json(D) + "\n", encoding="utf-8")
    return pad


def schrijf_js(D: dict, pad: str | Path) -> Path:
    """Schrijf `window.D = <json>;` voor factsheet.html."""
    pad = Path(pad)
    pad.parent.mkdir(parents=True, exist_ok=True)
    pad.write_text(f"window.D = {naar_json(D)};\n", encoding="utf-8")
    return pad
