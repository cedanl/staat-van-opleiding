"""Afwerking: noten kloppen met het beeld, labels overlappen nooit, rustige pagina 3."""

from __future__ import annotations

import pytest

from svo.blokken import NA1_ORDE, STAPEL_NAAM, STAPEL_UITLEG, bouw_factsheet, stapel_noot
from svo.cohort import STATUSSEN, kies_opleiding
from tests.test_instelling import laad

# twee svg-teksten die elkaar raken, of een streepje (lijn) dat door een label loopt
OVERLAP_JS = r"""(() => { const uit = [];
  document.querySelectorAll('svg').forEach(s => {
    const t = [...s.querySelectorAll('text')].filter(x => x.textContent.trim()).map(x => [x.textContent, x.getBoundingClientRect()]);
    for (let i = 0; i < t.length; i++) for (let j = i + 1; j < t.length; j++) { const a = t[i][1], b = t[j][1];
      if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 3) uit.push(t[i][0] + ' / ' + t[j][0]); }
    s.querySelectorAll('line').forEach(l => { const r = l.getBoundingClientRect(); if (r.width > 2) return;
      t.forEach(([x, b]) => { if (r.left > b.left + 1 && r.left < b.right - 1 && r.bottom > b.top + 2 && r.top < b.bottom - 2) uit.push('lijn door ' + x); }); });
  }); return uit; })()"""


def _genoemd(noot: str) -> set[str]:
    """De namen (zoals in het beeld) die de noot uitlegt."""
    return {STAPEL_NAAM.get(g, g) for g in STAPEL_UITLEG if f"{STAPEL_NAAM.get(g, g)} =" in noot}


def _namen(groepen) -> set[str]:
    return {STAPEL_NAAM.get(g, g) for g in groepen if g in STAPEL_UITLEG}


def test_stapel_noot_legt_alleen_uit_wat_in_het_beeld_staat():
    noot = stapel_noot(NA1_ORDE, [{"groep": "Nog in de opleiding"}, {"groep": "Gestopt"}],
                       [{"groep": "Studeert nog"}, {"groep": "Gestopt"}])  # fmt: skip
    assert _genoemd(noot) == {"Nog in de opleiding", "Gestopt", "Studeert nog (hier of elders)"}
    assert "Gewisseld" not in noot and "samen met een verwante groep" in noot
    assert "verwante groep" not in stapel_noot(NA1_ORDE, [{"groep": "Gestopt"}])


@pytest.mark.parametrize("opl", ["B Fixture Bedrijf", "M Fixture Beleid", "Ad Fixture Zorg"])
def test_noten_op_pagina_3_noemen_precies_de_getoonde_groepen(instelling, opl):
    D = bouw_factsheet(instelling, kies_opleiding(instelling, opl))
    paren = []
    if D["eerste"] and D["eerste"]["jaar"]:
        paren.append((D["eerste"]["noot"], D["eerste"]["delen"] + D["eerste"]["vdelen"]))
    sn = D["succes"]["status_nieuw"]
    if sn:
        paren.append((D["succes"]["noot_status"], sn["delen"] + sn["vdelen"]))
    for noot, delen in paren:
        getoond = {q["groep"] for q in delen}
        assert _genoemd(noot) == _namen(getoond)
        assert ("verwante groep" in noot) == any(g not in NA1_ORDE + STATUSSEN for g in getoond)


def test_master_heeft_geen_switchregels_in_de_bijlage(instelling):
    D = bouw_factsheet(instelling, kies_opleiding(instelling, "M Fixture Beleid"))
    assert not [r for r in D["bijlage"]["regels"] if r["id"].startswith("switch")]


@pytest.mark.parametrize("opl", ["B Fixture Bedrijf", "M Fixture Beleid"])
def test_geen_label_overlapt_en_geen_streepje_door_een_label(browser, instelling, opl):
    page, _ = laad(browser, bouw_factsheet(instelling, kies_opleiding(instelling, opl)))
    assert page.evaluate(OVERLAP_JS) == []
    page.close()


def test_pagina_3_heeft_gelijke_tussenruimte_tussen_de_rijen(browser, basis):
    page, _ = laad(browser, basis)
    gaten = page.evaluate("""(() => { const g = document.querySelectorAll('.page')[2].querySelector('.grid');
      const rijen = [...new Set([...g.children].map(c => Math.round(c.getBoundingClientRect().top)))].sort((a, b) => a - b);
      const onder = r => Math.max(...[...g.children].filter(c => Math.round(c.getBoundingClientRect().top) === r).map(c => c.getBoundingClientRect().bottom));
      return rijen.slice(1).map((r, i) => r - onder(rijen[i])); })()""")
    assert len(gaten) == 2 and abs(gaten[0] - gaten[1]) < 1.5
    assert max(gaten) <= 12 * 96 / 25.4 + 1  # niet meer dan 12 mm
    page.close()


def test_oordeel_op_de_groepenpagina_loopt_niet_over_de_getallen(browser, basis):
    # zoals HBO-ICT: "27% · n = 1.466" naast "11 procentpunt minder uitval"
    import copy

    D = copy.deepcopy(basis)
    for g in D["groepen"]["groepen"]:
        g["contrast"].update(d=-11.0, lo=-15.0, hi=-7.0, zeker=True, oordeel="11 procentpunt minder uitval",
                             na=1488, nb=1466, pa=16.4, pb=27.3)  # fmt: skip
    page, _ = laad(browser, D)
    assert page.evaluate(OVERLAP_JS) == []
    page.close()
