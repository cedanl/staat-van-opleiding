"""CLI op het verzonnen 1CHO-bestand (altijd beschikbaar, ook in CI): exitcodes en foutmeldingen."""

from __future__ import annotations

from pathlib import Path

import pytest

from svo import cli
from svo.blokken import bouw_factsheet
from svo.cohort import kies_opleiding, lees_instelling

FIXTURE = Path(__file__).parent / "fixtures" / "synthetisch_1cho.csv"


def draai(*argv: str) -> int:
    with pytest.raises(SystemExit) as e:
        cli.main(list(argv))
    return e.value.code


def test_onbekende_opleiding_geeft_melding_zonder_traceback_en_exit_1(tmp_path, capsys):
    code = draai("bereken", "--invoer", str(FIXTURE), "--opleiding", "B Bestaat Niet",
                 "--uit", str(tmp_path))  # fmt: skip
    assert code == 1
    err = capsys.readouterr().err
    assert "B Bestaat Niet" in err and "Traceback" not in err


def test_onbekende_vorm_geeft_melding_en_exit_1(tmp_path, capsys):
    code = draai("bereken", "--invoer", str(FIXTURE), "--opleiding", "B Fixture Bedrijf",
                 "--vorm", "deeltijd", "--uit", str(tmp_path))  # fmt: skip
    assert code == 1
    assert "deeltijd" in capsys.readouterr().err


def test_alle_met_een_mislukte_opleiding_geeft_exit_1(tmp_path, monkeypatch, capsys):
    echt = cli.bouw_factsheet

    def kapot(inst, opl, *a, **k):
        if opl.naam == "B Fixture Bedrijf":
            raise RuntimeError("kapot")
        return echt(inst, opl, *a, **k)

    monkeypatch.setattr(cli, "bouw_factsheet", kapot)
    code = draai("bereken", "--invoer", str(FIXTURE), "--alle", "--uit", str(tmp_path), "--geen-js")
    assert code == 1
    assert "Overgeslagen: B Fixture Bedrijf" in capsys.readouterr().err
    assert len(list(tmp_path.glob("*.json"))) == 2  # de rest is wel gemaakt


def test_gelukte_run_geeft_exit_0(tmp_path):
    code = draai("bereken", "--invoer", str(FIXTURE), "--opleiding", "Ad Fixture Zorg",
                 "--uit", str(tmp_path), "--geen-js")  # fmt: skip
    assert code == 0 and (tmp_path / "ad-fixture-zorg.json").exists()


# ---- rooktests: reken- en renderpad voor Ad, hbo-bachelor en master zonder demodata -------------
OPLEIDINGEN = {
    "Ad Fixture Zorg": ("ad", ["uitval", "rend", "switch"]),
    "B Fixture Bedrijf": ("hbo_ba", ["uitval", "rend", "switch"]),
    "M Fixture Beleid": ("wo_ma", ["rend_nom", "rend", "uitval"]),
}
SLEUTELS = {"meta", "lead", "opvallend", "kerncijfers", "instroom", "eerste", "succes",
            "groepen", "bijlage", "definities"}  # fmt: skip


@pytest.fixture(scope="module")
def instelling():
    return lees_instelling(FIXTURE)


@pytest.mark.parametrize("naam", OPLEIDINGEN)
def test_bereken_geeft_verwachte_sleutels_en_aantallen(instelling, naam):
    typ, kc_ids = OPLEIDINGEN[naam]
    D = bouw_factsheet(instelling, kies_opleiding(instelling, naam))
    assert set(D) == SLEUTELS
    assert D["meta"]["type"] == typ and D["meta"]["demo"] is False
    assert [k["id"] for k in D["kerncijfers"]] == ["instroom", *kc_ids]
    # 30 eerstejaars per cohort 2019-2024, daarvoor niemand
    assert D["kerncijfers"][0]["waarde"] == "30"
    volume = {v["jaar"]: v["n"] for v in D["instroom"]["volume"]}
    assert {j: n for j, n in volume.items() if j >= 2019} == dict.fromkeys(range(2019, 2025), 30)
    assert all(n == 0 for j, n in volume.items() if j < 2019)
    assert [r["n"] for r in D["bijlage"]["opl"]] == [30] * 6  # laatste 6 cohorten
    assert (D["eerste"] is None) == (typ == "wo_ma")
    # de enige opleiding van een type heeft geen vergelijkingsgroep: n's daar zijn 0, geen crash
    assert D["kerncijfers"][1]["nv"] in (0, None)


def chromium_ontbreekt(err: str) -> bool:
    return "Chromium start niet" in err


@pytest.mark.parametrize("naam", OPLEIDINGEN)
def test_maak_schrijft_pdf_voor_elk_type(tmp_path, capsys, naam):
    pytest.importorskip("playwright")
    code = draai("maak", "--invoer", str(FIXTURE), "--opleiding", naam, "--uit", str(tmp_path))
    err = capsys.readouterr().err
    if code != 0 and chromium_ontbreekt(err):
        pytest.skip("Chromium niet geinstalleerd")
    assert code == 0, err
    pdf = next(tmp_path.glob("factsheet_*.pdf"))
    assert pdf.read_bytes().startswith(b"%PDF")
    import pypdfium2 as pdfium

    assert len(pdfium.PdfDocument(str(pdf))) == 4  # Ad, bachelor en master: altijd 4 pagina's


def test_voorbeeld_kopieert_naar_de_opgegeven_map(tmp_path, capsys):
    pytest.importorskip("playwright")
    doel = tmp_path / "mijn" / "voorbeelden"
    code = draai("maak", "--invoer", str(FIXTURE), "--opleiding", "Ad Fixture Zorg",
                 "--uit", str(tmp_path / "uit"), "--voorbeeld", str(doel))  # fmt: skip
    err = capsys.readouterr().err
    if code != 0 and chromium_ontbreekt(err):
        pytest.skip("Chromium niet geinstalleerd")
    assert code == 0, err
    assert (doel / "factsheet_ad-fixture-zorg.pdf").exists()
