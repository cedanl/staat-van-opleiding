"""CLI op het verzonnen 1CHO-bestand (altijd beschikbaar, ook in CI): exitcodes en foutmeldingen."""

from __future__ import annotations

from pathlib import Path

import pytest

from svo import cli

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
