"""Opdrachtregel: `svo maak|bereken --invoer <1cho.csv> (--opleiding "<naam>" ... | --alle) [--uit uit/]`."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

import polars as pl

from .blokken import bouw_factsheet
from .cohort import Instelling, kies_opleiding, lees_instelling
from .export import schrijf_js, schrijf_json, slug
from .logo import logo_data_uri
from .render import Renderer, RenderFout


def alle_opleidingen(inst: Instelling) -> list[str]:
    """Alle opleidingsnamen van de instelling met minstens een eerstejaars-cohort."""
    codes = set(inst.coh_alle["code"].drop_nulls().to_list())
    namen = inst.r.filter(pl.col("code").is_in(list(codes)))["naam"].drop_nulls().unique()
    return sorted(namen.to_list())


def _logo(args: argparse.Namespace) -> str | None:
    """Data-URI van het logo uit --logo of SVO_LOGO; een onbruikbaar bestand is een duidelijke fout."""
    pad = getattr(args, "logo", None) or os.environ.get("SVO_LOGO")
    return logo_data_uri(pad) if pad else None


def _opleidingen(args: argparse.Namespace, inst: Instelling):
    """Geef per opleiding `(naam, slug, D)`; bij --alle slaat een mislukte opleiding over."""
    if args.alle:
        namen, vorm = alle_opleidingen(inst), None  # een vorm geldt alleen voor losse opleidingen
    else:
        namen, vorm = args.opleiding, args.vorm
    gebruikt: set[str] = set()
    mislukt = 0
    logo = _logo(args)
    for naam in namen:
        try:
            opl = kies_opleiding(inst, naam, vorm)
            D = bouw_factsheet(inst, opl, logo=logo)
        except ValueError as e:  # onbekende opleiding of vorm: een nette melding, geen traceback
            mislukt += 1
            print(f"Fout: {naam}: {e}", file=sys.stderr)
            continue
        except Exception as e:  # bij --alle mag een opleiding die niet lukt de rest niet tegenhouden
            if not args.alle:
                raise
            mislukt += 1
            print(f"Overgeslagen: {naam}: {e}", file=sys.stderr)
            continue
        s = slug(naam)
        if s in gebruikt:  # twee namen met dezelfde slug: de code maakt ze uniek
            s = f"{s}-{opl.code}"
        gebruikt.add(s)
        yield naam, s, D
    args.aantal, args.mislukt = len(namen), mislukt


def bereken(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    inst = lees_instelling(args.invoer, studielast=args.studielast, dec_pad=args.dec)
    t_inlezen = time.perf_counter() - t0
    uit = Path(args.uit)
    laatste = None
    t1 = time.perf_counter()
    for _naam, s, D in _opleidingen(args, inst):
        pad = schrijf_json(D, uit / f"{s}.json")
        laatste = D
        print(f"Geschreven: {pad} ({time.perf_counter() - t1:.2f} s)")
        t1 = time.perf_counter()
    if laatste is not None and not args.geen_js:
        js = Path(args.js) if args.js else uit / "data.js"
        schrijf_js(laatste, js)
        print(f"Geschreven: {js}")
    totaal = time.perf_counter() - t0
    print(
        f"Klaar: {args.aantal - args.mislukt} van {args.aantal} opleidingen in {totaal:.2f} s "
        f"(inlezen en voorbereiden {t_inlezen:.2f} s)"
    )
    return 1 if args.mislukt else 0


def maak(args: argparse.Namespace) -> int:
    """Bereken en render: `uit/factsheet_<slug>.pdf` per opleiding."""
    t0 = time.perf_counter()
    try:
        _logo(args)  # vroeg controleren: een kapot logo mag niet pas na het inlezen opvallen
    except ValueError as e:
        print(f"Fout: {e}", file=sys.stderr)
        return 1
    inst = lees_instelling(args.invoer, studielast=args.studielast, dec_pad=args.dec)
    uit = Path(args.uit)
    gemaakt = 0
    fouten = 0
    try:
        with Renderer() as r:
            t1 = time.perf_counter()
            for naam, s, D in _opleidingen(args, inst):
                try:
                    pdf = r.pdf(D, uit / f"factsheet_{s}.pdf")
                except RenderFout as e:
                    if not args.alle:
                        raise
                    fouten += 1
                    print(f"Mislukt: {naam}: {e}", file=sys.stderr)
                    continue
                if args.voorbeeld:
                    doel = Path(args.voorbeeld)
                    doel.mkdir(parents=True, exist_ok=True)
                    shutil.copy(pdf, doel / pdf.name)
                gemaakt += 1
                print(f"PDF: {pdf} ({time.perf_counter() - t1:.2f} s)")
                t1 = time.perf_counter()
            for w in r.waarschuwingen:
                print(f"Waarschuwing: {w}", file=sys.stderr)
            if r.geblokkeerd:
                print(f"Waarschuwing: netwerkverzoeken geblokkeerd: {r.geblokkeerd[:3]}", file=sys.stderr)
    except RenderFout as e:
        print(f"Fout: {e}", file=sys.stderr)
        return 1
    print(f"Klaar: {gemaakt} van {args.aantal} PDF's in {time.perf_counter() - t0:.2f} s")
    return 1 if args.mislukt or fouten else 0


def ververs(args: argparse.Namespace) -> int:
    from .verversen import ververs_studielast

    ververs_studielast(args.bron, args.uit)
    return 0


def demodata(args: argparse.Namespace) -> int:
    from .demodata import maak_demodata

    for pad in maak_demodata(args.uit, args.seed):
        print(f"Geschreven: {pad} ({pad.stat().st_size / 1e6:.1f} MB)")
    return 0


def preview(args: argparse.Namespace) -> int:
    from .preview import maak_preview

    maak_preview(args.pdf, args.map, args.dpi)
    return 0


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
    b.add_argument("--studielast", help="DUO-studielasttabel (standaard: de meegeleverde tabel)")
    b.add_argument("--js", help="pad voor data.js (standaard <uit>/data.js)")
    b.add_argument("--geen-js", action="store_true", help="schrijf geen data.js")
    b.set_defaults(functie=bereken)
    m = sub.add_parser("maak", help="bereken en maak per opleiding een PDF (Playwright)")
    m.add_argument("--invoer", required=True, help="1CHO-bestand (;-gescheiden)")
    g2 = m.add_mutually_exclusive_group(required=True)
    g2.add_argument("--opleiding", action="append", help='opleidingsnaam, bijv. "M Marketing"')
    g2.add_argument("--alle", action="store_true", help="alle opleidingen van de instelling")
    m.add_argument("--uit", default="uit", help="uitvoermap (standaard uit/)")
    m.add_argument("--vorm", help="opleidingsvorm (standaard: de vorm met de meeste eerstejaars)")
    m.add_argument("--dec", help="decodeertabel Dec_instellingscode.csv (instellingscode;naam)")
    m.add_argument("--studielast", help="DUO-studielasttabel (standaard: de meegeleverde tabel)")
    m.add_argument(
        "--logo",
        metavar="PAD",
        help="logo van de instelling (png, jpg of svg; ook via SVO_LOGO), getoond op alle pagina's",
    )
    m.add_argument(
        "--voorbeeld",
        nargs="?",
        const="voorbeelden",
        metavar="MAP",
        help="kopieer de PDF's ook naar MAP (zonder MAP: voorbeelden/ in de huidige map)",
    )
    m.set_defaults(functie=maak)
    v = sub.add_parser("ververs-studielast", help="haal de DUO-studielasttabel opnieuw op (CKAN)")
    v.add_argument("bron", nargs="?", help="een al gedownload DUO-csv gebruiken i.p.v. downloaden")
    v.add_argument("--uit", help="uitvoerbestand (standaard: de meegeleverde tabel)")
    v.set_defaults(functie=ververs)
    dd = sub.add_parser("demodata", help="maak verzonnen 1CHO-bestanden (wo-instelling en hogeschool)")
    dd.add_argument("--uit", default="data/demo", help="uitvoermap (standaard data/demo/)")
    dd.add_argument("--seed", type=int, default=None, help="andere seed (standaard vast)")
    dd.set_defaults(functie=demodata)
    pv = sub.add_parser("preview", help="PNG per pagina van een factsheet-PDF")
    pv.add_argument("pdf")
    pv.add_argument("map")
    pv.add_argument("--dpi", type=int, default=110)
    pv.set_defaults(functie=preview)
    args = p.parse_args(argv)
    raise SystemExit(args.functie(args))
