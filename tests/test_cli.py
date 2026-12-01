"""De opdrachtregel schrijft per opleiding een JSON en een data.js voor het template."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from svo.cli import main

DEMO = Path(
    os.environ.get(
        "SVO_DEMO",
        r"C:\Users\Aslam\Projects\staat-van-onderwijsinstelling\data\EV299XX24_DEMO_enriched.csv",
    )
)

pytestmark = pytest.mark.skipif(not DEMO.exists(), reason=f"demodata ontbreekt: {DEMO}")


def test_bereken_een_opleiding_schrijft_json_en_data_js(tmp_path):
    with pytest.raises(SystemExit) as e:
        main(
            ["bereken", "--invoer", str(DEMO), "--opleiding", "M Marketing", "--uit", str(tmp_path)]
        )
    assert e.value.code == 0
    D = json.loads((tmp_path / "m-marketing.json").read_text(encoding="utf-8"))
    assert D["meta"]["opleiding"] == "Marketing"
    js = (tmp_path / "data.js").read_text(encoding="utf-8")
    assert js.startswith("window.D = {") and js.rstrip().endswith("};")
    assert json.loads(js[len("window.D = ") :].rstrip().rstrip(";")) == D


def test_alle_opleidingen_in_een_run(tmp_path):
    with pytest.raises(SystemExit) as e:
        main(["bereken", "--invoer", str(DEMO), "--alle", "--uit", str(tmp_path), "--geen-js"])
    assert e.value.code == 0
    bestanden = sorted(p.name for p in tmp_path.glob("*.json"))
    assert len(bestanden) == 24
    assert "b-tandheelkunde.json" in bestanden and not (tmp_path / "data.js").exists()


def test_maak_schrijft_pdf(tmp_path, capsys):
    pytest.importorskip("playwright")
    with pytest.raises(SystemExit) as e:
        main(["maak", "--invoer", str(DEMO), "--opleiding", "M Marketing", "--uit", str(tmp_path)])
    err = capsys.readouterr().err
    if e.value.code != 0 and "Chromium start niet" in err:
        pytest.skip("Chromium niet geinstalleerd")
    assert e.value.code == 0, err
    pdf = tmp_path / "factsheet_m-marketing.pdf"
    assert pdf.read_bytes().startswith(b"%PDF")
