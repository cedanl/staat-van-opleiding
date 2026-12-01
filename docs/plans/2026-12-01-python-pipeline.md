# Plan: pipeline naar Python

## Wat nu stroef loopt

1. **Drie talen en een shellscript:** bash (`render.sh`) → R (`bereken.R`) → JS in HTML → headless Chrome met vast Windows-pad.
2. **Per opleiding opnieuw inlezen:** `render.sh` start `Rscript` per opleiding; het hele 1CHO-bestand wordt elke keer gelezen. Alle opleidingen van een instelling draaien is traag.
3. **Leunt op interne functies van staat1cho** (`staat1cho:::categoriseer_vooropleiding`, `ONBEKENDE_POSTCODES`): R-package installeren of `STAAT1CHO_DIR` zetten, alleen voor twee hulpobjecten.
4. **Assets buiten de repo** (`~/.cache/ceda/npuls-assets/0.3.0/`) en lettertype via internet: renderen werkt niet offline of op een andere machine zonder voorbereiding.
5. **Renderen op tijd i.p.v. op signaal:** `--virtual-time-budget=20000`; geen garantie dat de layout klaar is.
6. **Geen tests;** één script van 638 regels; `render.sh` geeft geen 1CHO-pad door.

## Doel

Eén commando, één taal voor rekenen en renderen, alle opleidingen in één run, getest:

```
uv run svo maak --invoer 1cho.csv [--opleiding "M Marketing" | --alle] [--uit uit/]
uv run svo ververs-studielast
```

## Ontwerp

- **Python >= 3.13, uv, polars** (zelfde stack als staat-van-onderwijsinstelling-mbo / `smbo`).
- **Modules** (`src/svo/`): `inlezen.py` (1CHO, één keer), `cohort.py` (definities: cohort, uitval, switch, rendement, doorstroom), `studielast.py`, `regels.py` (Wilson-BI, verschil, regels), `blokken.py` (per pagina het datamodel), `export.py` (JSON per opleiding), `render.py`, `cli.py`.
- **Datamodel als dataclasses/pydantic** in plaats van een losse lijst: het contract tussen rekenen en template staat vast en wordt getest.
- **Rekenen: één keer per instelling.** Studentniveau-uitkomsten (`verrijk`, `status_op`) voor alle opleidingen tegelijk; daarna per opleiding alleen filteren en aggregeren.
- **Template blijft HTML + SVG**, het tekenwerk in JS blijft voorlopig. Data gaat als JSON in de pagina in plaats van `window.D` uit een los `data.js`.
- **Renderen met Playwright (Python):** één browser voor alle PDF's, wacht op `window.klaar = true` dat het template zet na tekenen en `pas()`. Geen Chrome-pad, geen tijdbudget.
- **Assets en lettertype in het pakket** (package-data): Npuls-assets 0.3.0 vastgezet in de repo, General Sans lokaal (licentie Fontshare eerst nakijken; anders alleen downloaden bij `svo setup`). Renderen werkt dan offline.
- **Geen R meer:** `categoriseer_vooropleiding` en `ONBEKENDE_POSTCODES` overnemen in Python (klein), met bronvermelding.

## Aanpak: eerst gelijk, dan anders

1. **Pariteit:** Python levert voor 3 testopleidingen (wo-ba, hbo-ba of Ad, master) op demodata exact dezelfde JSON als `bereken.R` (getallen tot op 6 decimalen, teksten gelijk). Een `pytest` vergelijkt met vastgelegde R-uitvoer (`tests/golden/*.json`).
2. **Dan pas** de 4-paginaversie (`2026-12-01-factsheet-4-paginas.md`) in Python bouwen; golden files bijwerken.
3. R-bestanden (`bereken.R`, `render.sh`, `preview.R`, `ververs_studielast.R`) weg zodra pariteit groen is.

## Taken

| Taak | Wat | Model |
|---|---|---|
| P0 | Golden files: R-uitvoer van 3 opleidingen vastleggen | Haiku |
| P1 | Skelet: uv-project, `svo` CLI, pytest, CI (GitHub Actions) | Haiku |
| P2 | `inlezen.py`, `studielast.py`, vooropleiding/postcodes overnemen, tests | Sonnet |
| P3 | `cohort.py`: definities met eigen unittests op kleine handgemaakte data (randgevallen: terugkeerder, diploma elders, schakel, master-doorstroom) | Sonnet |
| P4 | `regels.py` + `blokken.py` + `export.py`, tot pariteitstest groen | Sonnet |
| P5 | `render.py` met Playwright, `window.klaar` in template, assets en font in pakket | Sonnet |
| P6 | `--alle`: hele instelling in één run, tijd meten | Haiku |
| P7 | Eindreview branch: definities, pariteit, privacy | Opus |
| P8 | README en wiki bijwerken, R-bestanden weg | Haiku |

**Klaar als:** `uv run svo maak --invoer <demo> --alle` maakt alle PDF's offline in één run, pariteitstest groen, geen R nodig.

## Twijfels

- **Definities naar het package:** de README zegt dat de eigen definities later naar `staat1cho` (R) gaan. Met Python wordt dat een tweede implementatie naast R, met risico op verschillende cijfers. Keuze: definities in Python laten (en `smbo`-stijl aanhouden) of later één gedeelde bron.
- **Collega's die R gebruiken** (CEDA-team, instellingen met R-omgeving) kunnen niet meer zelf aanpassen zonder Python.
- **Tekenen naar Python (server-side SVG):** kan later; nu niet nodig, het JS-template werkt.
