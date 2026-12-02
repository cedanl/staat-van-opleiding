"""Instelling in beeld: vergelijkingsgroep met instellingsnaam, optioneel logo, vier gelijke tegels, lokaal lettertype."""

from __future__ import annotations

import argparse
import copy
import re
from pathlib import Path

import pytest

from svo import cli, render
from svo.blokken import bouw_factsheet
from svo.cohort import kies_opleiding, lees_instelling
from svo.export import naar_json
from svo.logo import logo_data_uri

FIXTURE = Path(__file__).parent / "fixtures" / "synthetisch_1cho.csv"
DEMO_LOGO = Path(__file__).parent / "fixtures" / "demo-logo.svg"
LANG = "Hogeschool van Arnhem en Nijmegen"
NETWERK = re.compile(r"^(https?|wss?)://")


@pytest.fixture(scope="module")
def instelling():
    return lees_instelling(FIXTURE)


@pytest.fixture(scope="module")
def basis(instelling):
    """Datamodel van een bachelor met een instroomgroei voor opleiding en vergelijking (zelf ingevuld)."""
    D = bouw_factsheet(instelling, kies_opleiding(instelling, "B Fixture Bedrijf"))
    D["instroom"]["nieuw"]["d"], D["instroom"]["nieuw"]["d_vgl"] = 30.0, -10.0
    return D


# ---- vergelijkingsgroep krijgt de instellingsnaam ---------------------------------------------------------------
def test_vergelijking_noemt_de_instelling(instelling):
    opl = kies_opleiding(instelling, "B Fixture Bedrijf")
    assert opl.vgl_kort == f"alle hbo-bachelors van {instelling.inst_naam}"
    assert opl.vgl_lang == (
        f"alle hbo-bachelors van {instelling.inst_naam} (voltijd), zonder deze opleiding"
    )
    D = bouw_factsheet(instelling, opl)
    assert D["meta"]["vgl_kort"] == opl.vgl_kort and D["meta"]["vgl_lang"] == opl.vgl_lang


def test_vergelijking_per_niveau(instelling):
    assert kies_opleiding(instelling, "Ad Fixture Zorg").vgl_kort.startswith("alle Ad's van ")
    assert kies_opleiding(instelling, "M Fixture Beleid").vgl_kort.startswith(
        "alle wo-masters van "
    )


# ---- logo -------------------------------------------------------------------------------------------------------
def test_logo_data_uri_svg_en_png(tmp_path):
    assert logo_data_uri(DEMO_LOGO).startswith("data:image/svg+xml;base64,")
    from PIL import Image

    png = tmp_path / "logo.png"
    Image.new("RGB", (8, 4), "#7A1F3D").save(png)
    assert logo_data_uri(png).startswith("data:image/png;base64,")


@pytest.mark.parametrize(
    ("naam", "inhoud", "melding"),
    [
        ("logo.gif", b"GIF89a", "png-, jpg- of svg"),
        ("logo.png", b"geen plaatje", "geen geldig png"),
        ("logo.svg", b"<html></html>", "geen geldig svg"),
        ("logo.svg", b"", "leeg"),
    ],
)
def test_logo_onbruikbaar_geeft_duidelijke_fout(tmp_path, naam, inhoud, melding):
    pad = tmp_path / naam
    pad.write_bytes(inhoud)
    with pytest.raises(ValueError, match=melding):
        logo_data_uri(pad)


def test_logo_ontbrekend_bestand_geeft_duidelijke_fout(tmp_path):
    with pytest.raises(ValueError, match="niet te lezen"):
        logo_data_uri(tmp_path / "bestaat-niet.png")


def test_logo_zit_alleen_in_het_model_als_het_is_opgegeven(instelling):
    opl = kies_opleiding(instelling, "B Fixture Bedrijf")
    assert "logo" not in bouw_factsheet(instelling, opl)["meta"]
    uri = logo_data_uri(DEMO_LOGO)
    assert bouw_factsheet(instelling, opl, logo=uri)["meta"]["logo"] == uri


def test_cli_kapot_logo_stopt_met_melding(tmp_path, capsys):
    kapot = tmp_path / "kapot.png"
    kapot.write_bytes(b"xx")
    with pytest.raises(SystemExit) as e:
        cli.main(["maak", "--invoer", str(FIXTURE), "--opleiding", "B Fixture Bedrijf",
                  "--uit", str(tmp_path), "--logo", str(kapot)])  # fmt: skip
    assert e.value.code == 1
    err = capsys.readouterr().err
    assert "kapot.png" in err and "Traceback" not in err
    assert not list(tmp_path.glob("*.pdf"))


def test_cli_logo_via_omgeving_en_optie(monkeypatch):
    monkeypatch.delenv("SVO_LOGO", raising=False)
    assert cli._logo(argparse.Namespace(logo=None)) is None
    monkeypatch.setenv("SVO_LOGO", str(DEMO_LOGO))
    assert cli._logo(argparse.Namespace(logo=None)).startswith("data:image/svg+xml")
    assert cli._logo(argparse.Namespace(logo=str(DEMO_LOGO))).startswith("data:image/svg+xml")


# ---- het template in een echte browser, zonder netwerk -----------------------------------------------------------
@pytest.fixture
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    ctx = pw.sync_playwright().start()
    try:
        b = ctx.chromium.launch()
    except pw.Error:
        ctx.stop()
        pytest.skip("Chromium niet geinstalleerd")
    yield b
    b.close()
    ctx.stop()


def laad(browser, D):
    """Open het template met `D`; blokkeer alle netwerkverzoeken en geef (pagina, geblokkeerde urls) terug."""
    geblokkeerd: list[str] = []

    def blokkeer(route):
        geblokkeerd.append(route.request.url)
        route.abort()

    page = browser.new_page(viewport={"width": 794, "height": 1123})
    page.route(NETWERK, blokkeer)
    page.add_init_script("window.D = " + naar_json(D) + ";")
    page.goto(render.TEMPLATE.as_uri(), wait_until="domcontentloaded")
    page.wait_for_function("window.klaar === true", timeout=60_000)
    assert page.evaluate("window.renderfout || null") is None
    return page, geblokkeerd


def test_lettertype_laadt_lokaal_zonder_netwerk(browser, basis):
    page, geblokkeerd = laad(browser, basis)
    assert geblokkeerd == []
    assert page.evaluate("window.fontOk") is True
    assert page.evaluate("""document.fonts.check('600 10pt "Plus Jakarta Sans"')""") is True
    assert page.evaluate("getComputedStyle(document.body).fontFamily").startswith(
        '"Plus Jakarta Sans"'
    )
    page.close()


def test_template_en_css_laden_geen_fonts_van_internet():
    assets = Path(render.__file__).parent / "assets"
    for pad in (render.TEMPLATE, assets / "web" / "npuls.css"):
        tekst = pad.read_text(encoding="utf-8").lower()
        assert "fontshare" not in tekst and "googleapis" not in tekst, pad
    assert (assets / "fonts" / "PlusJakartaSans.ttf").read_bytes()[:4] == b"\x00\x01\x00\x00"
    assert (
        "SIL OPEN FONT LICENSE"
        in (assets / "fonts" / "OFL.txt").read_text(encoding="utf-8").upper()
    )


def test_pdf_renderen_blokkeert_netwerk_en_slaagt(tmp_path, basis):
    pytest.importorskip("playwright")
    try:
        with render.Renderer() as r:
            r.pdf(basis, tmp_path / "x.pdf")
            assert r.geblokkeerd == []
    except render.RenderFout as e:
        if "Chromium" in str(e):
            pytest.skip("Chromium niet geinstalleerd")
        raise
    assert (tmp_path / "x.pdf").read_bytes().startswith(b"%PDF")


TEGEL_JS = """[...document.querySelectorAll('.page:first-child .kc')].map(k => {
  const r = k.getBoundingClientRect(), o = e => k.querySelector(e).getBoundingClientRect();
  return {h: Math.round(r.height), bars: Math.round(o('.bars').top - r.top), spark: Math.round(o('.spark').top - r.top),
          trend: Math.round(o('.trendregel').top - r.top), voet: Math.round(o('.vgl').top - r.top),
          delen: ['.label', '.chip', '.getal', '.bars svg', '.spark svg', '.trendregel', '.vgl'].map(s => !!k.querySelector(s))}; })"""


def test_vier_tegels_hebben_dezelfde_opbouw_en_hoogte(browser, basis):
    page, _ = laad(browser, basis)
    tegels = page.evaluate(TEGEL_JS)
    assert len(tegels) == 4
    assert all(all(t["delen"]) for t in tegels)
    for sleutel in ("h", "bars", "spark", "trend", "voet"):
        assert len({t[sleutel] for t in tegels}) == 1, (sleutel, tegels)
    page.close()


BALKEN_JS = """(() => { const svg = document.querySelector('.page .kc .bars svg'),
  rects = f => [...svg.querySelectorAll('rect')].filter(r => r.getAttribute('fill') === f);
  const xw = f => rects(f).map(r => [+r.getAttribute('x'), +r.getAttribute('width')]);
  return {blauw: xw('#3D68EC'), oranje: xw('#DD784B'), nul: svg.querySelectorAll('line').length,
          tekst: [...svg.querySelectorAll('text')].map(t => t.textContent)}; })()"""


def test_instroomtegel_heeft_twee_balken_en_een_nullijn(browser, basis):
    page, _ = laad(browser, basis)
    bars = page.evaluate(BALKEN_JS)
    assert len(bars["blauw"]) == 1 and len(bars["oranje"]) == 1 and bars["nul"] >= 1
    assert "+30%" in bars["tekst"] and "−10%" in bars["tekst"]
    assert "deze opleiding" in bars["tekst"]
    assert any(t.startswith("alle hbo-bachelors van ") for t in bars["tekst"])
    # plus rechts van de nullijn, min links ervan
    (x_opl, w_opl), (x_vgl, w_vgl) = bars["blauw"][0], bars["oranje"][0]
    assert x_vgl + w_vgl <= x_opl + 0.01 and w_opl > 0 and w_vgl > 0
    page.close()


def test_logo_op_alle_pagina_s_en_zonder_logo_niet(browser, basis):
    zonder, _ = laad(browser, basis)
    assert zonder.locator(".logokaart, .koplogo").count() == 0
    zonder.close()
    D = copy.deepcopy(basis)
    D["meta"]["logo"] = logo_data_uri(DEMO_LOGO)
    met, _ = laad(browser, D)
    assert met.locator(".cover .logokaart img").count() == 1
    assert met.locator(".kop2 .koplogo").count() == 3
    alts = met.evaluate(
        "[...document.querySelectorAll('.logokaart img, .koplogo')].map(i => i.alt)"
    )
    assert alts == [D["meta"]["instelling"]] * 4
    assert met.evaluate(
        "[...document.querySelectorAll('.logokaart img, .koplogo')].every(i => i.naturalWidth > 0)"
    )
    met.close()


OVERLOOP_JS = """(() => { const uit = [];
  document.querySelectorAll('.kc').forEach((k, i) => { const r = k.getBoundingClientRect();
    if (k.scrollHeight > k.clientHeight + 1 || k.scrollWidth > k.clientWidth + 1) uit.push('tegel ' + i + ' loopt over');
    k.querySelectorAll('svg text').forEach(t => { const b = t.getBoundingClientRect();
      if (b.right > r.right - 4 || b.left < r.left) uit.push('tekst buiten tegel ' + i + ': ' + t.textContent); }); });
  document.querySelectorAll('.page').forEach((p, i) => { const r = p.getBoundingClientRect();
    p.querySelectorAll('.body > *, .cover > *:not(.bogen), .kop2 > *:not(.bogen)').forEach(e => { const b = e.getBoundingClientRect();
      if (b.bottom > r.bottom + 1 || b.right > r.right + 1) uit.push('pagina ' + i + ' loopt over: ' + (e.getAttribute('class') || e.tagName)); });
    const body = p.querySelector('.body');
    if (body && body.scrollHeight > body.clientHeight + 1) uit.push('inhoud pagina ' + i + ' is te hoog'); });
  return uit; })()"""


def test_lange_instellingsnaam_en_logo_laten_niets_overlopen(browser, instelling):
    lang = copy.copy(instelling)
    lang.inst_naam = LANG
    D = bouw_factsheet(
        lang, kies_opleiding(lang, "B Fixture Bedrijf"), logo=logo_data_uri(DEMO_LOGO)
    )
    D["instroom"]["nieuw"]["d"], D["instroom"]["nieuw"]["d_vgl"] = 30.0, -10.0
    page, _ = laad(browser, D)
    fouten = page.evaluate(OVERLOOP_JS)
    assert fouten == [], "; ".join(fouten)
    page.close()
