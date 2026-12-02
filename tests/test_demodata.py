"""Demodata: deterministisch, leesbaar voor de pipeline, gekalibreerd op `docs/demodata.md`, en elk niveau
geeft een factsheet van 4 pagina's."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from svo.blokken import bouw_factsheet
from svo.cohort import kies_opleiding, lees_instelling
from svo.demodata import INSTELLINGEN, Generator, Instelling, Opl, bestandsnaam, maak_demodata
from svo.studielast import lees_studielast, studielast_op
from tests.kengetallen import kengetallen

DOC = Path(__file__).parents[1] / "docs" / "demodata.md"
NIVEAU = {"wo_ba": "WO-BA", "wo_ma": "WO-MA", "hbo_ba": "HBO-BA", "ad": "HBO-AD", "hbo_ma": "HBO-MA"}
ECTS = {"wo_ba": 180, "hbo_ba": 240, "ad": 120}


def doelen() -> dict[str, tuple[float, float]]:
    """`sleutel -> (doel, marge)` uit de tabel in docs/demodata.md."""
    rij = re.compile(r"^\| `([a-z_]+\.[a-z_0-9]+)` \| [^|]+ \| ([\d.]+) \| ([\d.]+) \|", re.MULTILINE)
    return {k: (float(d), float(m)) for k, d, m in rij.findall(DOC.read_text(encoding="utf-8"))}


@pytest.fixture(scope="module")
def bestanden(tmp_path_factory):
    return maak_demodata(tmp_path_factory.mktemp("demo"))


@pytest.fixture(scope="module")
def instellingen(bestanden):
    return {p.name: lees_instelling(p) for p in bestanden}


def test_doelen_staan_in_de_documentatie():
    d = doelen()
    assert len(d) >= 25
    assert {"wo_ba.uitval1", "hbo_ba.uitval1", "ad.rend_kpi", "wo_ma.rend_nom1"} <= set(d)


def test_codes_bestaan_met_juist_niveau_en_studielast():
    sl = lees_studielast()
    for inst in INSTELLINGEN:
        namen = [o.naam for o in inst.opleidingen]
        assert len(namen) == len(set(namen)), inst.naam
        for o in inst.opleidingen:
            vormen = ["voltijd"] * bool(o.n) + ["deeltijd"] * bool(o.deeltijd)
            for vorm in vormen:
                for jaar in range(2008, 2025):
                    s = studielast_op(sl, o.code, vorm, jaar)
                    assert s is not None, (o.naam, vorm)
                    assert s.niveau == NIVEAU[o.type], (o.naam, s)
                    assert s.ects == ECTS.get(o.type, 60 * o.nominaal), (o.naam, s)


def test_deterministisch():
    klein = Instelling(
        naam="Demo", code="99DU", sector="wo", regio=[((3500, 3585), 1)], andere={"wo": "99XA",
        "wo2": "99XB", "hbo": "99XH"},
        opleidingen=[Opl("B X", "50001", "wo_ba", 40, door=(("M X", 1),)),
                     Opl("M X", "60001", n=20, type="wo_ma", nom=1)],
    )  # fmt: skip
    assert Generator(klein, 1).maak() == Generator(klein, 1).maak()
    assert Generator(klein, 1).maak() != Generator(klein, 2).maak()


def test_bestanden_komen_door_inlezen(bestanden, instellingen):
    assert [p.name for p in bestanden] == [bestandsnaam(i) for i in INSTELLINGEN]
    for spec in INSTELLINGEN:
        inst = instellingen[bestandsnaam(spec)]
        assert inst.is_demo and inst.inst_naam == spec.naam and inst.L == 2024
        assert inst.r["jaar"].null_count() == 0 and inst.r["pnr"].null_count() == 0
        assert set(inst.r["type"].unique()) <= {"wo_ba", "wo_ma", "hbo_ba", "ad", "hbo_ma"}
        verwacht = {o.naam for o in spec.opleidingen}
        assert set(inst.coh_alle["naam"].unique()) == verwacht


def test_landelijke_gemiddelden_binnen_de_marge(instellingen):
    gemeten = {}
    for inst in instellingen.values():
        gemeten |= kengetallen(inst)
    fout = [
        f"{k}: {gemeten.get(k)} (doel {d} ± {m})"
        for k, (d, m) in doelen().items()
        if k not in gemeten or abs(gemeten[k] - d) > m
    ]
    assert not fout, "\n".join(fout)


@pytest.mark.parametrize(
    ("bestand", "opleiding", "vorm"),
    [
        ("wo", "B Informatica", None),
        ("wo", "M Economie", None),
        ("wo", "B Klassieke Talen", None),  # klein: privacypaden
        ("hbo", "B HBO-ICT", None),
        ("hbo", "B Social Work", "deeltijd"),
        ("hbo", "Ad Ondernemen", None),
        ("hbo", "M Leren en Innoveren", None),
    ],
)
def test_elk_niveau_geeft_een_factsheet_van_4_paginas(instellingen, tmp_path, bestand, opleiding, vorm):
    pytest.importorskip("playwright")
    pdfium = pytest.importorskip("pypdfium2")
    from svo.render import Renderer, RenderFout

    inst = next(v for k, v in instellingen.items() if f"_{bestand}_" in k)
    D = bouw_factsheet(inst, kies_opleiding(inst, opleiding, vorm))
    try:
        with Renderer() as r:
            pdf = r.pdf(D, tmp_path / "f.pdf")
    except RenderFout as e:
        if "Chromium" in str(e):
            pytest.skip("Chromium niet geinstalleerd")
        raise
    assert len(pdfium.PdfDocument(pdf)) == 4
