"""Eerlijke en leesbare beelden: balken op 0-100%, rendement als horizontale balken, stapelbalken met directe labels."""

from __future__ import annotations

import copy

import pytest

from tests.test_instelling import laad

BLAUW, ORANJE = "#3D68EC", "#DD784B"

# verhouding (gevulde balk / spoor) per gekleurde balk in een svg; het spoor is de grijze rect op dezelfde hoogte
VERHOUDING_JS = """svg => { const rs = [...svg.querySelectorAll('rect')];
  return rs.filter(r => ['BLAUW', 'ORANJE'].includes(r.getAttribute('fill'))).map(r => {
    const y = r.getAttribute('y'), spoor = rs.find(q => q.getAttribute('y') === y && /rgba/.test(q.getAttribute('fill') || ''));
    return {w: +r.getAttribute('width'), h: +r.getAttribute('height'), spoor: spoor ? +spoor.getAttribute('width') : null}; }); }""".replace("BLAUW", BLAUW).replace("ORANJE", ORANJE)


def test_tegelbalken_staan_op_een_schaal_van_0_tot_100(browser, basis):
    D = copy.deepcopy(basis)
    k = next(k for k in D["kerncijfers"] if k["id"] == "uitval")
    k.update(o=50.0, v=25.0)
    page, _ = laad(browser, D)
    i = [x["id"] for x in D["kerncijfers"]].index("uitval")
    svg = page.locator(".page").nth(0).locator(".kc").nth(i).locator(".bars svg")
    balken = svg.evaluate(VERHOUDING_JS)
    assert [round(b["w"] / b["spoor"], 2) for b in balken] == [0.5, 0.25]
    page.close()


def test_rendement_is_horizontaal_op_een_schaal_van_0_tot_100(browser, basis):
    D = copy.deepcopy(basis)
    page, _ = laad(browser, D)
    blok = page.locator(".page").nth(2).locator(".blok").nth(2)
    assert "rendement" in blok.inner_text().lower()
    balken = [b for svg in blok.locator("svg[role=img]").all() for b in svg.evaluate(VERHOUDING_JS)]
    verwacht = [v for r in D["succes"]["rend"] if not r["leeg"] for v in (r["o"], r["v"]) if v is not None]
    assert len(balken) == len(verwacht) >= 2
    for b, v in zip(balken, verwacht, strict=True):
        assert b["w"] > b["h"]  # horizontaal
        assert b["w"] / b["spoor"] == pytest.approx(max(v, 0) / 100, abs=0.03)
    assert blok.locator(".legenda").count() == 0  # labels staan bij de balken
    page.close()


def test_stapelbalken_hebben_directe_labels_en_geen_legenda(browser, basis):
    D = copy.deepcopy(basis)
    D["eerste"]["delen"] = [
        {"groep": "Nog in de opleiding", "n": 60, "aandeel": 80.0},
        {"groep": "Andere opleiding", "n": 10, "aandeel": 6.0},
        {"groep": "Gestopt", "n": 10, "aandeel": 14.0},
    ]
    page, _ = laad(browser, D)
    p3 = page.locator(".page").nth(2)
    eerste = p3.locator(".blok").nth(0)
    assert eerste.locator(".legenda").count() == 0
    teksten = eerste.locator("svg[role=img]").evaluate("s => [...s.querySelectorAll('text')].map(t => t.textContent)")
    alles = " ".join(teksten)
    for naam, p in [("Nog in de opleiding", "80%"), ("Andere opleiding", "6%"), ("Gestopt", "14%")]:
        assert naam in alles and p in alles, (naam, teksten)
    assert "overig" not in p3.inner_text().lower()
    page.close()


LABELS_JS = """svg => { const box = e => { const b = e.getBoundingClientRect(); return {l: b.left, r: b.right, top: b.top, bottom: b.bottom}; };
  return {segs: [...svg.querySelectorAll('rect.seg')].map(box),
          binnen: [...svg.querySelectorAll('text.lbl:not(.onder)')].map(t => ({t: t.textContent, ...box(t)})),
          onder: [...svg.querySelectorAll('text.lbl.onder')].map(t => ({t: t.textContent, ...box(t)}))}; }"""


def _los(a, b) -> bool:
    return a["r"] <= b["l"] or b["r"] <= a["l"] or a["bottom"] <= b["top"] or b["bottom"] <= a["top"]


def test_kleine_segmenten_krijgen_een_label_onder_de_balk_zonder_overlap(browser, basis):
    D = copy.deepcopy(basis)
    D["eerste"]["delen"] = [
        {"groep": "Nog in de opleiding", "n": 60, "aandeel": 80.0},
        {"groep": "Gewisseld", "n": 10, "aandeel": 6.0},
        {"groep": "Ander niveau of elders", "n": 10, "aandeel": 5.0},
        {"groep": "Gestopt", "n": 10, "aandeel": 9.0},
    ]
    page, _ = laad(browser, D)
    svg = page.locator(".page").nth(2).locator(".blok").nth(0).locator("svg[role=img]")
    lb = svg.evaluate(LABELS_JS)
    box = svg.bounding_box()
    assert {x["t"] for x in lb["onder"]} == {"Gewisseld van opleiding 6%", "Ander niveau 5%"}
    for a in lb["onder"]:
        assert box["x"] - 1 <= a["l"] and a["r"] <= box["x"] + box["width"] + 1, a  # binnen het beeld
        assert all(_los(a, s) for s in lb["segs"]), a  # onder de balk, niet erop
        assert all(_los(a, b) for b in lb["onder"] if b is not a), a  # labels overlappen elkaar niet
    for a in lb["binnen"]:  # een label in de balk past in een segment
        assert any(s["l"] - 1 <= a["l"] and a["r"] <= s["r"] + 1 for s in lb["segs"]), a
    page.close()


def test_instroom_per_cohort_staat_als_staafjes_vanaf_0(browser, basis):
    # 343 naast 386 mag er niet uitzien als een ineenstorting: de hoogte is evenredig met het aantal
    D = copy.deepcopy(basis)
    D["instroom"]["nieuw"]["spark"] = [{"jaar": j, "n": n} for j, n in zip(range(2019, 2025), [386, 376, 343, 350, 378, 375], strict=True)]
    page, _ = laad(browser, D)
    svg = page.locator(".page").nth(1).locator(".blok").nth(0).locator("svg[role=img]")
    staven = svg.evaluate("s => [...s.querySelectorAll('rect')].map(r => [+r.getAttribute('height'), r.getAttribute('fill')])")
    assert len(staven) == 6
    hoogte = [h for h, _ in staven]
    assert hoogte[2] / hoogte[0] == pytest.approx(343 / 386, rel=0.01)  # vanaf 0: geen afgekapte as
    assert staven[-1][1] == BLAUW and all(f != BLAUW for _, f in staven[:-1])  # het nieuwste cohort valt op
    assert "386" in svg.text_content() and "375" in svg.text_content()  # het aantal staat erbij
    page.close()
