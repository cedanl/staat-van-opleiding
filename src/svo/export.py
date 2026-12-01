"""Wegschrijven: JSON per opleiding en `data.js` (`window.D = ...;`) voor het bestaande template."""

from __future__ import annotations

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


def naar_json(D: dict) -> str:
    return json.dumps(_schoon(D), ensure_ascii=False, indent=2)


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
