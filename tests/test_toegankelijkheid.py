"""Pagina 3 en 4 en toegankelijkheid: vier blokken met een beeld, leesbare tekst, contrast, taal en structuur."""

from __future__ import annotations

import copy
import re

import pytest

from svo import render
from svo.blokken import bouw_factsheet
from svo.cohort import kies_opleiding
from svo.logo import logo_data_uri
from tests.test_instelling import DEMO_LOGO, LANG, OVERLOOP_JS, laad


@pytest.fixture(scope="module")
def master(instelling):
    return bouw_factsheet(instelling, kies_opleiding(instelling, "M Fixture Beleid"))


# ---- pagina 3: vier blokken, elk één beeld --------------------------------------------------------------------
BLOKKEN_JS = """[...document.querySelectorAll('.page')[2].querySelectorAll('.blok')].map(b => ({
  kop: b.querySelector('.bloktitel').textContent,
  beelden: b.querySelectorAll('svg[role=img]').length,
  leeg: !!b.querySelector('.leeg')}))"""


def test_pagina_3_heeft_vier_blokken_met_elk_een_beeld(browser, basis):
    page, _ = laad(browser, basis)
    blokken = page.evaluate(BLOKKEN_JS)
    assert len(blokken) == 4
    assert [b["beelden"] for b in blokken if not b["leeg"]] == [1] * len(blokken)
    tekst = page.evaluate("document.querySelectorAll('.page')[2].innerText")
    assert "vooropleiding" not in tekst.lower()  # uitkomst per vooropleiding is van pagina 3 af
    assert "vóór 1 februari" not in tekst
    page.close()


def test_pagina_3_master_heeft_ook_vier_blokken(browser, master):
    page, _ = laad(browser, master)
    blokken = page.evaluate(BLOKKEN_JS)
    assert len(blokken) == 4
    assert {b["kop"] for b in blokken}  # elk blok heeft een kop
    assert not page.evaluate("document.querySelectorAll('.page')[2].innerText.includes('Doorstroom')")
    page.close()


def test_rendementskop_gaat_over_alle_eerstejaars_zoals_het_beeld(basis, master):
    for D in (basis, master):
        assert "herinschrijvers" not in D["succes"]["rend_kop"]
        assert D["succes"]["rend_kop"].startswith("Binnen ")


def test_balklabels_gebruiken_overal_de_lange_vergelijkingsnaam(browser, basis):
    page, _ = laad(browser, basis)
    lang = basis["meta"]["vgl_kort"]
    assert " van " in lang
    korte = page.evaluate(
        """[...document.querySelectorAll('.page')[2].querySelectorAll('svg text')].map(t => t.textContent)
        .filter(t => /^alle (wo|hbo)-bachelors$/.test(t.trim()))"""
    )
    assert korte == []
    teksten = page.evaluate(
        "[...document.querySelectorAll('.page')[2].querySelectorAll('svg text')].map(t => t.textContent)"
    )
    assert sum(t.startswith(lang) for t in teksten) >= 2
    page.close()


# ---- de stapelbalk: kleine segmenten krijgen hun label buiten de balk ------------------------------------------
STAPEL_JS = """(() => { const svg = document.querySelectorAll('.page')[2].querySelector('.blok svg[role=img]');
  const rij = [...svg.querySelectorAll('rect')].filter(r => +r.getAttribute('height') === 22);
  const balk = rij[0].getBoundingClientRect(), teksten = [...svg.querySelectorAll('text')].map(t => ({t: t.textContent, r: t.getBoundingClientRect()}));
  return {balkOnder: balk.bottom, balkTop: balk.top, teksten: teksten.map(x => ({t: x.t, l: x.r.left, r: x.r.right, top: x.r.top, bottom: x.r.bottom}))}; })()"""


def test_kleine_segmenten_staan_buiten_de_balk_en_overlappen_niet(browser, basis):
    D = copy.deepcopy(basis)
    D["eerste"]["delen"] = [
        {"groep": "Nog in de opleiding", "n": 60, "aandeel": 80.0},
        {"groep": "Gewisseld", "n": 10, "aandeel": 6.0},
        {"groep": "Ander niveau of elders", "n": 10, "aandeel": 5.0},
        {"groep": "Gestopt", "n": 10, "aandeel": 9.0},
    ]
    page, _ = laad(browser, D)
    r = page.evaluate(STAPEL_JS)
    pct = {x["t"]: x for x in r["teksten"] if re.fullmatch(r"\d+%", x["t"])}
    assert set(pct) >= {"80%", "9%", "6%", "5%"}
    # groot genoeg: in de balk; kleiner dan 8%: onder de balk
    assert r["balkTop"] < pct["80%"]["top"] < r["balkOnder"]
    assert r["balkTop"] < pct["9%"]["top"] < r["balkOnder"]
    assert pct["6%"]["top"] >= r["balkOnder"] and pct["5%"]["top"] >= r["balkOnder"]
    kleine = sorted((pct["6%"], pct["5%"]), key=lambda x: x["l"])
    naast_elkaar = kleine[0]["r"] <= kleine[1]["l"]
    onder_elkaar = kleine[0]["bottom"] <= kleine[1]["top"] or kleine[1]["bottom"] <= kleine[0]["top"]
    assert naast_elkaar or onder_elkaar
    page.close()


# ---- tekstgrootte en contrast ----------------------------------------------------------------------------------
KLEIN_JS = """(() => { const uit = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) { if (!n.textContent.trim()) continue; const e = n.parentElement;
    if (e.closest('script, style, defs, symbol') || e.closest('[aria-hidden=true]')) continue;
    const px = parseFloat(getComputedStyle(e).fontSize); if (px < 9.33)  /* 7 pt */  uit.push(n.textContent.trim().slice(0, 40) + ' = ' + (px * 0.75).toFixed(1) + 'pt'); }
  return uit; })()"""


@pytest.mark.parametrize("fix", ["basis", "master"])
def test_niets_kleiner_dan_7_pt(browser, request, fix):
    page, _ = laad(browser, request.getfixturevalue(fix))
    klein = page.evaluate(KLEIN_JS)
    assert klein == [], klein[:10]
    page.close()


CONTRAST_JS = """(() => {
  const lum = ([r, g, b]) => { const f = v => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const kleur = s => { const m = s.match(/[\\d.]+/g); return m ? m.map(Number) : null; };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const bg = e => { for (let n = e; n; n = n.parentElement) { const c = kleur(getComputedStyle(n).backgroundColor); if (c && (c.length < 4 || c[3] > 0.9)) return c.slice(0, 3); } return [255, 255, 255]; };
  const uit = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) { if (!n.textContent.trim()) continue; const e = n.parentElement;
    if (e.closest('script, style, defs, symbol') || e.closest('[aria-hidden=true]')) continue;
    const cs = getComputedStyle(e), px = parseFloat(cs.fontSize), vet = +cs.fontWeight >= 600;
    const groot = px >= 24 || (vet && px >= 18.66), min = groot ? 3 : 4.5;
    let fg, ondergrond;
    if (e instanceof SVGElement) { fg = kleur(cs.fill); const svg = e.ownerSVGElement, b = e.getBoundingClientRect(), cx = (b.left + b.right) / 2, cy = (b.top + b.bottom) / 2;
      const rects = [...svg.querySelectorAll('rect')].filter(r => { const q = r.getBoundingClientRect(); return cx > q.left && cx < q.right && cy > q.top && cy < q.bottom && !/rgba/.test(r.getAttribute('fill') || ''); });
      const hex = rects.length ? rects[rects.length - 1].getAttribute('fill') : null;
      ondergrond = !hex ? bg(svg.parentElement) : hex[0] === '#' ? [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16)) : kleur(hex).slice(0, 3); }
    else { fg = kleur(cs.color); ondergrond = bg(e); }
    if (!fg) continue; const r = ratio(fg.slice(0, 3), ondergrond);
    if (r < min) uit.push(n.textContent.trim().slice(0, 40) + ': ' + r.toFixed(2) + ' < ' + min); }
  return uit; })()"""


@pytest.mark.parametrize("fix", ["basis", "master"])
def test_tekstcontrast_voldoet_aan_wcag_aa(browser, request, fix):
    page, _ = laad(browser, request.getfixturevalue(fix))
    laag = page.evaluate(CONTRAST_JS)
    assert laag == [], laag[:10]
    page.close()


def test_tekst_in_segmenten_is_wit_of_zwart_met_voldoende_contrast(browser, basis):
    page, _ = laad(browser, basis)
    for kleur in ["#3D68EC", "#DD784B", "#00AF81", "#F4D74B", "#A9BFF7", "#7FD7C0", "#DCDCE0"]:
        inkt = page.evaluate(f"inkt('{kleur}')")
        assert inkt in ("#fff", "#000")
        lum = page.evaluate(f"lumi('{kleur}')")
        lum_inkt = 1.0 if inkt == "#fff" else 0.0
        ratio = (max(lum, lum_inkt) + 0.05) / (min(lum, lum_inkt) + 0.05)
        assert ratio >= 4.5, (kleur, ratio)
    page.close()


# ---- taal, titel, structuur -------------------------------------------------------------------------------------
def test_taal_titel_en_beschrijvingen_van_de_beelden(browser, basis):
    page, _ = laad(browser, basis)
    assert page.evaluate("document.documentElement.lang") == "nl"
    assert page.title() == f"Factsheet {basis['meta']['opleiding']} · {basis['meta']['instelling']}"
    # elke SVG is een beschreven beeld of verborgen (decoratief)
    zonder = page.evaluate(
        "[...document.querySelectorAll('svg')].filter(s => !s.closest('[aria-hidden=true]') && s.getAttribute('aria-hidden') !== 'true' && "
        "(s.getAttribute('role') !== 'img' || !(s.getAttribute('aria-label') || '').trim())).length"
    )
    assert zonder == 0
    assert page.evaluate("document.querySelectorAll('svg[role=img]').length") >= 10
    assert page.evaluate("[...document.querySelectorAll('svg.bogen')].every(s => s.getAttribute('aria-hidden') === 'true')")
    assert page.evaluate("[...document.querySelectorAll('img.illu')].every(i => i.alt === '')")
    page.close()


def test_pp_staat_de_eerste_keer_per_pagina_voluit_en_bi_alleen_in_de_bijlage(browser, basis):
    page, _ = laad(browser, basis)
    paginas = page.evaluate("[...document.querySelectorAll('.page')].map(p => p.innerText)")
    for t in paginas[:3]:
        assert not re.search(r"\bBI\b", t)
        assert "niet zeker" not in t
        eerste_pp = [m.start() for m in re.finditer(r"\bpp\b", t)]
        voluit = t.find("procentpunt")
        if eerste_pp:
            assert 0 <= voluit < eerste_pp[0], t[:200]
    page.close()


def test_pagina_4_toont_balken_en_oordeel_in_woorden(browser, basis):
    D = copy.deepcopy(basis)
    c = D["groepen"]["groepen"][0]["contrast"]
    c.update(d=18.0, lo=12.0, hi=24.0, zeker=True, pa=40.0, pb=22.0, na=80, nb=90, oordeel="18 procentpunt meer uitval")
    page, _ = laad(browser, D)
    tekst = page.evaluate("document.querySelectorAll('.page')[3].innerText")
    assert "18 procentpunt meer uitval" in tekst
    assert "niet zeker" not in tekst
    # twee balken per vergelijking: de balken staan in het beeld van de groepen
    assert page.evaluate("document.querySelectorAll('.page')[3].querySelector('svg[role=img]').querySelectorAll('rect').length") >= 4
    page.close()


def test_pagina_4_heeft_ruimte_met_lange_naam_en_logo(browser, instelling):
    lang = copy.copy(instelling)
    lang.inst_naam = LANG
    D = bouw_factsheet(lang, kies_opleiding(lang, "B Fixture Bedrijf"), logo=logo_data_uri(DEMO_LOGO))
    page, _ = laad(browser, D)
    assert page.evaluate(OVERLOOP_JS) == []
    ruimte = page.evaluate(
        """(() => { const p = document.querySelectorAll('.page')[3], b = p.querySelector('.body'), laatste = b.lastElementChild.getBoundingClientRect();
        return b.getBoundingClientRect().bottom - laatste.bottom; })()"""
    )
    assert ruimte >= 0
    page.close()


# ---- de PDF zelf --------------------------------------------------------------------------------------------------
def test_pdf_is_getagd_heeft_titel_en_bladwijzers(tmp_path, basis):
    pdfium = pytest.importorskip("pypdfium2")
    try:
        with render.Renderer() as r:
            pad = r.pdf(basis, tmp_path / "x.pdf")
    except render.RenderFout as e:
        if "Chromium" in str(e):
            pytest.skip("Chromium niet geinstalleerd")
        raise
    doc = pdfium.PdfDocument(str(pad))
    assert len(doc) == 4
    assert doc.get_metadata_value("Title") == f"Factsheet {basis['meta']['opleiding']} · {basis['meta']['instelling']}"
    assert bool(pdfium.raw.FPDF_StructTree_GetForPage(doc[0]))  # getagd: een structuurboom per pagina
    assert len(list(doc.get_toc())) >= 1  # bladwijzers uit de koppen


# ---- pagina 1: opgeruimde tegels -----------------------------------------------------------------------------------
def test_tegels_hebben_geen_overbodig_regeltje_en_de_sparkline_heeft_ruimte(browser, basis):
    page, _ = laad(browser, basis)
    tekst = page.evaluate("document.querySelectorAll('.page')[0].innerText")
    assert "opleiding tegen vergelijking" not in tekst
    assert tekst.count("Groei t.o.v. gemiddelde 3 jaar ervoor") == 1  # alleen de instroomtegel
    # de sparkline begint in alle tegels even ver onder de balken, en zijn eindlabel valt binnen de sparkline
    ruimte = page.evaluate(
        """[...document.querySelectorAll('.page')[0].querySelectorAll('.kc')].map(k => {
          const balk = k.querySelector('.bars svg').getBoundingClientRect().bottom, sp = k.querySelector('.spark svg').getBoundingClientRect();
          const buiten = [...k.querySelectorAll('.spark svg text')].some(t => t.getBoundingClientRect().top < sp.top - 1);
          return [Math.round(sp.top - balk), buiten]; })"""
    )
    assert len({r[0] for r in ruimte}) == 1 and ruimte[0][0] >= 2, ruimte
    assert not any(r[1] for r in ruimte)
    page.close()
