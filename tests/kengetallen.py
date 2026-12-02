"""Landelijk vergelijkbare kengetallen van een (demo)instelling, met de definities van de factsheet.

Per type (wo_ba, hbo_ba, ad, wo_ma, hbo_ma) gewogen over alle voltijdopleidingen: de tellers en noemers van
`cohort.per_cohort` opgeteld over de cohorten vanaf `VANAF`. Gebruikt door `test_demodata.py` en om de
generator te kalibreren (`uv run python -m tests.kengetallen data/demo/<bestand>`).
"""

from __future__ import annotations

import sys

import polars as pl

from svo.blokken import bouw_doorstroom
from svo.cohort import Instelling, kies_opleiding, per_cohort, verrijk_opleiding
from svo.vooropleiding import categoriseer_vooropleiding

VANAF = 2014  # eerdere cohorten missen nog doorstromers uit de eigen bachelors


def kengetallen(inst: Instelling) -> dict[str, float]:
    """`{"wo_ba.uitval1": 17.2, ...}` in procenten."""
    tel: dict[str, list[float]] = {}

    def plus(sleutel: str, k, n) -> None:
        if k is None or n is None:
            return
        t = tel.setdefault(sleutel, [0, 0])
        t[0] += k
        t[1] += n

    namen = sorted(set(inst.r["naam"].drop_nulls().to_list()))
    for naam in namen:
        try:
            opl = kies_opleiding(inst, naam, "voltijd")
        except ValueError:
            continue
        verrijk_opleiding(inst, opl)
        t = opl.type
        pc = per_cohort(opl.coh, list(range(VANAF, inst.L + 1)), inst.L, opl.rend_k, opl.herinschr,
                        opl.rend_kpi)  # fmt: skip
        for x in pc.values():
            if opl.is_master:
                plus(f"{t}.rend_nom", x[f"k_r{opl.nom}"], x[f"n_r{opl.nom}"])
                plus(f"{t}.rend_nom1", x[f"k_r{opl.nom + 1}"], x[f"n_r{opl.nom + 1}"])
                plus(f"{t}.gestopt", x["k_h"], x["n_h"])
            else:
                plus(f"{t}.uitval1", x["k_u"], x["n_u"])
                plus(f"{t}.switch1", x["k_s"], x["n_u"])
                kpi = opl.rend_kpi
                plus(f"{t}.rend_kpi", x[f"k_r{kpi}"], x[f"n_r{kpi}"])
                if opl.herinschr:
                    plus(f"{t}.rend_herinschr", x["k_rh"], x["n_rh"])
        if not opl.is_master:
            d = bouw_doorstroom(inst, opl, opl.coh, opl.vgl)
            if "n" in d:
                plus(f"{t}.doorstroom", d["direct"] / 100 * d["n"], d["n"])
    coh = inst.coh_alle.filter(pl.col("vorm") == "voltijd", pl.col("jaar") >= inst.L - 4)
    coh = coh.with_columns(categoriseer_vooropleiding(pl.col("vo_oms")).alias("voorop"))
    for t, x in coh.group_by("type"):
        n = x.height
        plus(f"{t[0]}.vrouw", (x["geslacht"] == "vrouw").sum(), n)
        plus(f"{t[0]}.intl", (x["int"] == "internationale student").sum(), n)
        if t[0] not in ("wo_ma", "hbo_ma"):
            for vo in ("havo", "vwo", "mbo"):
                plus(f"{t[0]}.vo_{vo}", (x["voorop"] == vo).sum(), n)
            plus(f"{t[0]}.vo_buitenland", x["voorop"].is_in(["buitenlands", "onbekend"]).sum(), n)
    return {k: 100 * a / b for k, (a, b) in sorted(tel.items()) if b}


if __name__ == "__main__":
    from svo.cohort import lees_instelling

    for pad in sys.argv[1:]:
        print(pad)
        for k, v in kengetallen(lees_instelling(pad)).items():
            print(f"  {k:24s} {v:5.1f}")
