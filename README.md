# Factsheet opleiding (prototype)

> **Prototype.** Dit is een verkenning van een factsheet per opleiding (ontstaan uit
> [issue #49](https://github.com/cedanl/staat-van-onderwijsinstelling/issues/49) van
> cedanl/staat-van-onderwijsinstelling). Het staat buiten het package `staat1cho` en gebruikt
> eigen definities die nog naar het package moeten. Gebruik de uitkomsten niet voor besluiten zolang dit
> een prototype is.

Een factsheet van 6 pagina's per opleiding (5 voor een master), in Npuls-huisstijl:

1. **Samenvatting**: kerncijfers met n en venster, één trendgrafiek, wat opvalt (vaste regels)
2. **Instroom**: volume per cohort (master: naar herkomst), samenstelling, woonplaats
3. **Eerste jaar** (alleen Ad en bachelor): uitval, switch, uitkomst per vooropleiding, vroeg stoppen
4. **Studiesucces**: status op nominaal + 1, rendement, studieduur, doorstroom naar een master
5. **Groepen**: uitval per groep met 95%-betrouwbaarheidsinterval, vaste vergelijkingen
6. **Bijlage**: kengetallen per cohort, definities, de regels

Geen AI: vaste regels bepalen wat opvalt. Een regel slaat alleen aan bij genoeg studenten
(minstens 30), een effect boven de drempel en een 95%-betrouwbaarheidsinterval zonder nul.

## Python (`svo`, in opbouw)

Het rekenwerk van `bereken.R` is ook beschikbaar als Python-pakket (uv, polars; geen R nodig).
Het levert dezelfde data; `tests/test_pariteit.py` vergelijkt met de R-uitvoer in `tests/golden/`.

```bash
uv run svo bereken --invoer 1cho.csv --opleiding "M Marketing" [--vorm voltijd] [--uit uit/]
uv run svo bereken --invoer 1cho.csv --alle            # alle opleidingen in een run
uv run pytest                                          # SVO_DEMO = pad naar het demobestand
```

Per opleiding komt er `uit/<slug>.json`; `uit/data.js` (`window.D = ...;`) is de laatst berekende
opleiding, voor `factsheet.html`. Het 1CHO-bestand wordt een keer gelezen.

## Draaien

Vanuit de root van deze repo:

```bash
bash render.sh "B International Business Administration" "M Marketing"
Rscript preview.R uit/factsheet_m-marketing.pdf <map-voor-png> # optioneel
```

Het package `staat1cho` is nodig voor twee hulpobjecten (`categoriseer_vooropleiding()` en
`ONBEKENDE_POSTCODES`, niet geexporteerd, dus `staat1cho:::`). Kies een van de twee:

- installeren: `remotes::install_github("cedanl/staat-van-onderwijsinstelling")`
- of `STAAT1CHO_DIR` zetten op een lokale clone van die repo (wordt met `devtools::load_all` geladen).
  Die clone levert ook het demobestand `data/EV299XX24_DEMO_enriched.csv`.

- `bereken.R` leest een 1CHO-bestand en schrijft `uit/data.js`. Argumenten: opleidingsnaam,
  uitvoerbestand, 1CHO-bestand, vorm (standaard de vorm met de meeste eerstejaars), decodeertabel
  instellingscode. Het 1CHO-bestand is verplicht, behalve als `STAAT1CHO_DIR` is gezet (dan het demobestand).
  `render.sh` geeft geen 1CHO-pad door; zet daarvoor `STAAT1CHO_DIR`.
- `factsheet.html` is het template. Het bevat geen opleidingsspecifieke tekst; alles komt uit `data.js`.
- `render.sh` maakt de PDF met headless Chrome (of Edge). Met `VOORBEELD=1` komt er een kopie in `voorbeelden/`.
- Uitvoer in `uit/` staat niet in git.

Nodig: R met dplyr, tidyr, readr, jsonlite, devtools (alleen met `STAAT1CHO_DIR`), pdftools (alleen preview),
Chrome of Edge, en het Npuls-assetpakket (logo, vormen, illustraties, `npuls.css`) in
`~/.cache/ceda/npuls-assets/0.3.0/` of in de map uit `NPULS_ASSETS_DIR`. Het assetpakket staat
niet in deze repo. De vorm "bogen" staat als SVG-pad in het template (bron: npuls-assets 0.3.0,
`vormen/bogen.svg`, CC BY-SA 4.0). Lettertype: General Sans via Fontshare; renderen vraagt dus internet.

## Studielast (nominale duur)

`data/studielast_croho.csv` is een uittreksel uit **DUO Open Onderwijsdata, Overzicht Erkenningen ho**
(`overzicht-erkenningen-ho`), licentie **CC-BY 4.0**, opgehaald op 30 november 2026. Per CROHO-code
(`ERKENDEOPLEIDINGSCODE` = `opleiding_actueel_equivalent` in 1CHO): niveau, vorm, studielast (EC) en
de geldigheidsperiode. Opnieuw ophalen: `Rscript ververs_studielast.R` (via de CKAN-API;
draait niet automatisch, zodat renderen offline werkt).

- Nominale duur = studielast / 60 jaar (dus × 12 maanden).
- Per code en vorm geldt het record dat loopt op 1 september van het cohortjaar; zonder geldig record het meest recente.
  Records met dezelfde studielast zijn samengevoegd tot één periode.
- Het niveau uit de tabel (HBO-AD, HBO-BA, WO-BA, HBO-MA, WO-MA) bepaalt het opleidingstype als de code er staat.
- Staat de code er niet in, dan geldt de standaard per type (Ad 2, hbo-bachelor 4, wo-bachelor 3,
  master `MASTER_NOMINAAL_STANDAARD_JAREN` = 3 jaar). De factsheet meldt dat dan op de cover en in de bijlage.

## Afwijkingen van de package-definities (later naar het package)

| Onderwerp | Package nu | Factsheet |
|---|---|---|
| Cohort | eerstejaars-instelling | eerstejaars-**opleiding**: hoofdinschrijving, `verblijfsjaar_actuele_opleiding_instelling == 1`, geen schakelprogramma, per vorm. Masters tellen zo ook doorstromers uit de eigen bachelor mee. |
| Uitval | afgeleid uit de laatste inschrijving ooit; terugkeerders ontbreken nog in recente cohorten, waardoor de uitval in recente cohorten kunstmatig stijgt | **vaste horizon**: niet ingeschreven bij de instelling op 1 oktober van jaar 2 en geen diploma. Master: gestopt zonder diploma binnen nominaal + 1. |
| Rendement-waarneembaarheid | een cohort te vroeg waarneembaar (diplomajaar = beginjaar van het studiejaar) | waarneembaar als instroomjaar + k <= laatste jaar in de data. Vensters per type (wo-ba 3/4/5, KPI herinschrijvers 4; master nominaal en nominaal + 1). |
| Switch en doorstroom | bachelor -> master telt als switch en als "diploma elders" | switch = **zelfde niveau** binnen 1 jaar; bachelor -> master is **doorstroom**; "diploma elders" alleen op hetzelfde niveau. |
| Opleidingscode | soms `opleidingscode`, soms het equivalent | overal `opleiding_actueel_equivalent` (CROHO). |
| Vergelijkingsgroep | "instelling" | zelfde type, zelfde nominale duur, zelfde vorm, zonder de opleiding zelf. |
| Nominale duur | niet aanwezig | DUO-studielast (zie hierboven). |

Verder: geen vo-blokken voor masters, privacyregel n < 10 overal (ook in stapels, met samenvoegen
als een cel uit het totaal af te leiden is), één vensterconventie (laatste cohort plus de laatste 3
cohorten samen, altijd met n).

## Voorbeelden

`voorbeelden/` bevat één PDF per testopleiding, gemaakt met **demodata** (de cijfers zijn niet echt).
