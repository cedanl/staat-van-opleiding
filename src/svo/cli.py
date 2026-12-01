"""Opdrachtregel: `svo bereken --invoer <1cho.csv> (--opleiding "<naam>" ... | --alle) [--uit uit/]`."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import polars as pl

from .blokken import bouw_factsheet
from .cohort import Instelling, kies_opleiding, lees_instelling
from .export import schrijf_js, schrijf_json, slug


def alle_opleidingen(inst: Instelling) -> list[str]:
    """Alle opleidingsnamen van de instelling met minstens een eerstejaars-cohort."""
    codes = set(inst.coh_alle["code"].drop_nulls().to_list())
    namen = inst.r.filter(pl.col("code").is_in(list(codes)))["naam"].drop_nulls().unique()
    return sorted(namen.to_list())


def bereken(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    inst = lees_instelling(args.invoer, studielast=args.studielast, dec_pad=args.dec)
    t_inlezen = time.perf_counter() - t0
    if args.alle:
        namen = alle_opleidingen(inst)
        vorm = None  # een vorm geldt alleen voor losse opleidingen
    else:
        namen = args.opleiding
        vorm = args.vorm
    uit = Path(args.uit)
    gebruikt: set[str] = set()
    mislukt: list[tuple[str, str]] = []
    laatste = None
    for naam in namen:
        t1 = time.perf_counter()
        try:
            opl = kies_opleiding(inst, naam, vorm)
            D = bouw_factsheet(inst, opl)
        except Exception as e:  # een opleiding die niet lukt mag de rest niet tegenhouden
            if not args.alle:
                raise
            mislukt.append((naam, f"{type(e).__name__}: {e}"))
            print(f"Overgeslagen: {naam}: {e}", file=sys.stderr)
            continue
        s = slug(naam)
        if s in gebruikt:  # twee namen met dezelfde slug: de code maakt ze uniek
            s = f"{s}-{opl.code}"
        gebruikt.add(s)
        pad = schrijf_json(D, uit / f"{s}.json")
        laatste = D
        print(f"Geschreven: {pad} ({time.perf_counter() - t1:.2f} s)")
    if laatste is not None and not args.geen_js:
        js = Path(args.js) if args.js else uit / "data.js"
        schrijf_js(laatste, js)
        print(f"Geschreven: {js}")
    totaal = time.perf_counter() - t0
    print(
        f"Klaar: {len(namen) - len(mislukt)} van {len(namen)} opleidingen in {totaal:.2f} s "
        f"(inlezen en voorbereiden {t_inlezen:.2f} s)"
    )
    return 1 if mislukt and not args.alle else 0


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="svo", description="Factsheet per opleiding (prototype).")
    sub = p.add_subparsers(dest="opdracht", required=True)
    b = sub.add_parser("bereken", help="bereken het datamodel (JSON) per opleiding")
    b.add_argument("--invoer", required=True, help="1CHO-bestand (;-gescheiden)")
    groep = b.add_mutually_exclusive_group(required=True)
    groep.add_argument("--opleiding", action="append", help='opleidingsnaam, bijv. "M Marketing"')
    groep.add_argument("--alle", action="store_true", help="alle opleidingen van de instelling")
    b.add_argument("--uit", default="uit", help="uitvoermap (standaard uit/)")
    b.add_argument("--vorm", help="opleidingsvorm (standaard: de vorm met de meeste eerstejaars)")
    b.add_argument("--dec", help="decodeertabel Dec_instellingscode.csv (instellingscode;naam)")
    b.add_argument("--studielast", help="DUO-studielasttabel (standaard data/studielast_croho.csv)")
    b.add_argument("--js", help="pad voor data.js (standaard <uit>/data.js)")
    b.add_argument("--geen-js", action="store_true", help="schrijf geen data.js")
    b.set_defaults(functie=bereken)
    args = p.parse_args(argv)
    raise SystemExit(args.functie(args))
