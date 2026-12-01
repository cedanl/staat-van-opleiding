"""Studielast verversen: parser op een kleine vastgelegde fixture, geen netwerk."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from svo.verversen import lees_bron, maak_uittreksel, schrijf_uittreksel, vind_csv_url

FIX = Path(__file__).parent / "fixtures"


def test_uittreksel_voegt_gelijke_studielast_samen_en_filtert():
    uit = maak_uittreksel(lees_bron(FIX / "duo_erkenningen.csv"))
    assert [
        (r["code"], r["vorm"], r["studielast"], r["begindatum"], r["einddatum"]) for r in uit
    ] == [
        ("25000", "voltijd", 60, "2010-09-01", ""),  # HBO-VO eruit
        ("30001", "voltijd", 240, "2002-09-01", "2010-09-01"),  # twee perioden samen
        ("30001", "voltijd", 180, "2010-09-01", ""),
    ]
    assert not any(r["code"] == "25001" for r in uit)  # lege studielast eruit


def test_schrijf_formaat_als_write_csv(tmp_path):
    uit = maak_uittreksel(lees_bron(FIX / "duo_erkenningen.csv"))
    pad = schrijf_uittreksel(uit, tmp_path / "s.csv")
    regels = pad.read_text(encoding="utf-8").splitlines()
    assert regels[0] == '"code","niveau","vorm","studielast","eenheid","begindatum","einddatum"'
    assert regels[1] == '"25000","WO-MA","voltijd",60,"ECTS_PUNT","2010-09-01",""'


def test_vind_csv_url_pakt_eerste_csv():
    meta = json.loads((FIX / "duo_package_show.json").read_text(encoding="utf-8"))
    assert vind_csv_url(meta).endswith("overzicht.CSV")
    with pytest.raises(ValueError):
        vind_csv_url({"result": {"resources": [{"url": "a.xlsx"}]}})


def test_ontbrekende_kolommen_geven_fout():
    with pytest.raises(ValueError, match="kolommen"):
        maak_uittreksel([{"a": "1"}])
