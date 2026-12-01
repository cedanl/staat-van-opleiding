"""Verzonnen 1CHO-bestand voor de rooktests: geen echte data, wel alle kolommen die `inlezen.py` leest.

`schrijf_1cho(pad, opleidingen)` schrijft een `;`-gescheiden bestand. Elke opleiding krijgt per
instroomjaar `n` eerstejaars. Studenten gedragen zich deterministisch op index `i`:
elke 5e valt na een jaar uit, elke 3e haalt het diploma na de nominale duur (als dat in de data past).
"""

from __future__ import annotations

import csv
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from svo.inlezen import KOLOMMEN

HOOFD = "hoofdinschrijving binnen het domein actuele instelling"
LAATSTE_JAAR = 2024
VOOROPLEIDINGEN = [
    "havo profiel economie & maatschappij",
    "vwo profiel natuur/techniek & natuur/gezondheid",
    "mbo economie niveau 4",
    "overig buitenlands diploma / Europees baccalaureaat",
]
POSTCODES = [1011, 3511, 5611, 6811, 9711, 6211, 8011, 2511]


@dataclass
class Opl:
    naam: str
    code: str
    niveau: str  # waarde van type_hoger_onderwijs_binnen_soort_hoger_onderwijs
    soort: str  # waarde van soort_hoger_onderwijs
    fase: str
    nominaal: int
    cohorten: dict[int, int] = field(default_factory=dict)  # instroomjaar -> aantal eerstejaars
    vorm: str = "voltijd"
    # student-index -> omschrijving vooropleiding (standaard: wisselt over vier soorten)
    vooropleiding: Callable[[int], str] | None = None


AD = Opl("Ad Fixture Zorg", "99001", "associate degree", "hoger beroepsonderwijs", "bachelor", 2)
HBO_BA = Opl("B Fixture Bedrijf", "99002", "bachelor-opleiding", "hoger beroepsonderwijs",
             "bachelor", 4)  # fmt: skip
WO_MA = Opl("M Fixture Beleid", "99003", "master-opleiding", "wetenschappelijk onderwijs",
            "master", 3)  # fmt: skip


def _rij(o: Opl, i: int, jaar: int, instroom: int, diploma: int | None) -> dict:
    vj = jaar - instroom + 1
    d = {k: "" for k in KOLOMMEN}
    d.update(
        persoonsgebonden_nummer=f"{o.code}{instroom}{i:03d}",
        inschrijvingsjaar=str(jaar),
        opleidingscode=o.code,
        opleiding_actueel_equivalent=o.code,
        opleidingscode_naam_opleiding=o.naam,
        opleidingsvorm=o.vorm,
        opleidingsfase_actueel=o.fase,
        type_hoger_onderwijs_binnen_soort_hoger_onderwijs=o.niveau,
        soort_hoger_onderwijs=o.soort,
        soort_inschrijving_actuele_instelling=HOOFD,
        verblijfsjaar_actuele_opleiding_instelling=f"{vj:02d}",
        actuele_instelling="99XX",
        geslacht="vrouw" if i % 2 else "man",
        leeftijd_per_peildatum_1_oktober=f"{19 + i % 4 + (3 if o.fase == 'master' else 0):03d}",
        indicatie_internationale_student=(
            "internationale student" if i % 7 == 0 else "geen internationale student"
        ),
        indicatie_eer_actueel="EER-student",
        eerste_jaar_in_het_hoger_onderwijs=str(instroom if i % 6 else instroom - 3),
        hoogste_vooropleiding_voor_het_ho_omschrijving_vooropleiding=o.vooropleiding(i)
        if o.vooropleiding
        else VOOROPLEIDINGEN[i % 4],
        gem_eindcijfer_vo_van_de_hoogste_vooropl_voor_het_ho=f"{65 + i % 20:03d}",
        hoogste_vooropleiding_binnen_het_ho="",
        instelling_van_de_hoogste_vooropl_binnen_het_ho="",
        postcodecijfers_student_op_1_oktober=str(POSTCODES[i % len(POSTCODES)]),
    )
    if diploma is not None and jaar == diploma:
        soort = "master" if o.fase == "master" else "bachelor"
        d.update(
            diplomajaar=str(diploma),
            soort_diploma_instelling=f"Hoofd-{soort}-diploma binnen de actuele instelling",
            datum_tekening_diploma=f"{diploma}0701",
        )
    return d


def rijen(opleidingen: list[Opl]) -> list[dict]:
    uit = []
    for o in opleidingen:
        for instroom, n in sorted(o.cohorten.items()):
            for i in range(n):
                uitval = i % 5 == 0
                diploma = instroom + o.nominaal - 1 if i % 3 == 0 and not uitval else None
                if diploma is not None and diploma > LAATSTE_JAAR:
                    diploma = None
                laatste = instroom if uitval else (diploma or instroom + o.nominaal + 1)
                for jaar in range(instroom, min(laatste, LAATSTE_JAAR) + 1):
                    uit.append(_rij(o, i, jaar, instroom, diploma))
    return uit


def schrijf_1cho(pad: str | Path, opleidingen: list[Opl]) -> Path:
    pad = Path(pad)
    pad.parent.mkdir(parents=True, exist_ok=True)
    with pad.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=KOLOMMEN, delimiter=";", lineterminator="\n")
        w.writeheader()
        w.writerows(rijen(opleidingen))
    return pad


def standaard_opleidingen() -> list[Opl]:
    """Drie opleidingen met elk zes cohorten (2019-2024) van 30 eerstejaars."""
    jaren = range(2019, LAATSTE_JAAR + 1)
    return [Opl(**{**o.__dict__, "cohorten": {j: 30 for j in jaren}}) for o in (AD, HBO_BA, WO_MA)]


if __name__ == "__main__":  # hergenereer tests/fixtures/synthetisch_1cho.csv
    schrijf_1cho(
        Path(__file__).parent / "fixtures" / "synthetisch_1cho.csv", standaard_opleidingen()
    )
