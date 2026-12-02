"""Ad: na het Ad-diploma stroomt een student door naar een hbo-bachelor, niet naar een master."""

from __future__ import annotations

from svo.blokken import bouw_doorstroom, bouw_factsheet
from svo.cohort import kies_opleiding, verrijk_opleiding
from tests.test_definities import AD, BACHELOR, DIPL_AD, ins, maak_inst

HBO = {**BACHELOR, "soort": "hoger beroepsonderwijs"}


def _instelling():
    rijen = []
    for i in range(12):  # 12 Ad-gediplomeerden, 10 beginnen direct aan de hbo-bachelor
        p = f"ad{i}"
        rijen.append(ins(p, 2018, "AD", naam="Ad Ondernemen", **AD))
        rijen.append(ins(p, 2019, "AD", vj=2, naam="Ad Ondernemen", dj=2019, soort_dipl=DIPL_AD, **AD))
        if i < 10:
            rijen.append(ins(p, 2020, "B", naam="B Bedrijfskunde", **HBO))
    return maak_inst(rijen)


def test_ad_doorstroom_is_naar_een_hbo_bachelor():
    inst = _instelling()
    opl = verrijk_opleiding(inst, kies_opleiding(inst, "Ad Ondernemen"))
    d = bouw_doorstroom(inst, opl, opl.coh, opl.vgl)
    assert d["n"] == 12 and round(d["direct"]) == 83
    assert d["vervolg"] == "bachelor"
    assert "aan een bachelor bij de instelling" in d["kop"]
    assert "Ad-diploma" in d["noot"] and "master" not in d["noot"]
    assert d["lijst"] == [{"naam": "Bedrijfskunde", "n": 10}]


def test_ad_definitie_doorstroom():
    inst = _instelling()
    D = bouw_factsheet(inst, kies_opleiding(inst, "Ad Ondernemen"))
    door = next(x for x in D["definities"] if x["t"] == "Doorstroom")
    assert "Ad-diploma" in door["d"] and "master" not in door["d"]
