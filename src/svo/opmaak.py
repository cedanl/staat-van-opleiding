"""Opmaak van getallen in Nederlandse tekst (zelfde conventies als de R-helpers `nl`, `pct`, `pp`)."""

from __future__ import annotations

import math


def is_na(x) -> bool:
    """Ontbrekende waarde: None of NaN (R: `is.na`)."""
    return x is None or (isinstance(x, float) and math.isnan(x))


def nl(x, d: int = 0) -> str:
    """Getal met decimaalkomma en punt als duizendtalscheiding (R: `formatC(..., big.mark = ".")`)."""
    if is_na(x):
        return "NA"
    s = f"{x:,.{d}f}"
    return s.replace(",", "\0").replace(".", ",").replace("\0", ".")


def pct(x) -> str:
    """Hele procenten; een streepje bij een ontbrekende waarde."""
    return "–" if is_na(x) else nl(x, 0) + "%"


def pp(x) -> str:
    """Verschil in procentpunt (altijd absoluut)."""
    return nl(abs(x), 0) + " procentpunt"


def zonder_prefix(x: str) -> str:
    """Haal "B ", "M " of "Ad " van het begin van een opleidingsnaam."""
    for p in ("B ", "M ", "Ad "):
        if x.startswith(p):
            return x[len(p) :]
    return x


def periode(jaren) -> str:
    """Cohortjaren als tekst: "2020–2022", "2022" of bij een gat "2020 en 2022"."""
    j = sorted(set(jaren))
    if not j:
        return ""
    if j[-1] - j[0] == len(j) - 1:
        return str(j[0]) if len(j) == 1 else f"{j[0]}–{j[-1]}"
    return ", ".join(str(x) for x in j[:-1]) + f" en {j[-1]}"
