# Factsheet opleiding (prototype)

> **Prototype.** Dit is een verkenning van een factsheet per opleiding (ontstaan uit
> [issue #49](https://github.com/cedanl/staat-van-onderwijsinstelling/issues/49) van
> cedanl/staat-van-onderwijsinstelling). Het staat buiten het package `staat1cho` en gebruikt
> eigen definities (`src/svo/cohort.py`). Gebruik de uitkomsten niet voor besluiten zolang dit
> een prototype is.

Een factsheet van 4 pagina's per opleiding (Ad, bachelor en master), in Npuls-huisstijl. De vergelijkingsgroep heet overal
"alle wo-bachelors van {instelling}" (en zo voor hbo-bachelors, Ad's en masters). Het nieuwste
waarneembare cohort is steeds het grootste element, met n, het cohortjaar en de vergelijkingsgroep; de
trend is alleen een kleine sparkline (zonder as) en een regel "t.o.v. gemiddelde 3 cohorten ervoor".
Gepoolde cijfers van 3 cohorten staan als kleine context eronder. Maximaal 4 beelden per pagina.

1. **Samenvatting**: vier tegels met dezelfde opbouw (instroom, uitval of gestopt, rendement, switch; bij instroom tonen de balken de groei t.o.v. de 3 jaar ervoor), wat opvalt (vaste regels)
2. **Instroom**: nieuwste cohort groot, met staafjes per cohort vanaf 0 (master: ook herkomst), samenstelling tegen de vergelijkingsgroep, woonplaats
3. **Studiesucces**: vier blokken, elk met precies één beeld en een kop die het antwoord geeft. Ad en bachelor: waar
   staat het nieuwste cohort na 1 jaar (stapelbalk, opleiding tegen vergelijking), waar na nominaal + 1 (zelfde vorm),
   rendement per venster (3/4/5 jaar: per venster twee horizontale balken zoals op de tegels) en doorstroom bij de
   instelling (wo-bachelor naar een master, Ad naar een hbo-bachelor; tegel in de opbouw van pagina 1). Een hbo-bachelor
   krijgt daar de studieduur van de afgestudeerden: een hogeschool heeft weinig masters en de stap naar een wo-master
   valt buiten de instelling (en haar 1CHO), dus doorstroom zou bijna altijd 0% zijn. Master: studieduur (stapelbalk), stand na nominaal + 1, rendement per
   venster en gestopt zonder diploma. Stapelbalken hebben directe labels (naam en percentage), geen legenda
4. **Groepen en bijlage**: per vaste vergelijking (bijv. mannen tegen vrouwen) twee balken met percentage en n en het
   oordeel in woorden ("18 procentpunt meer uitval" of "geen duidelijk verschil"; het 95%-interval staat alleen in de
   noot); een groep onder 10 gaat samen met een verwante groep (havo en vwo, of de leeftijden ernaast), en lukt dat
   niet veilig, dan staat er "te weinig studenten om te vergelijken". Kengetallen van de laatste 6 cohorten, definities en regels in kleine tekst

Percentages in balken staan op een spoor van 0 tot 100%; de instroomgroei staat op een symmetrische schaal van
minstens −25% tot +25%. Noten onder een beeld leggen precies de getoonde groepen uit.

Toegankelijkheid: niets kleiner dan 7 pt, tekstcontrast minstens 4,5:1 (WCAG AA; in gekleurde segmenten wit of zwart
naar contrast), `lang="nl"`, documenttitel "Factsheet {opleiding} · {instelling}", een getagde PDF met bladwijzers en
bij elke grafiek een beschrijving (`role="img"` met `aria-label`); decoratieve bogen en illustraties zijn verborgen.

Geen AI: vaste regels bepalen wat opvalt. Een regel slaat alleen aan bij genoeg studenten
(minstens 30), een effect boven de drempel en een 95%-betrouwbaarheidsinterval zonder nul. Afwijking
nu (nieuwste cohort, dan de laatste 3 cohorten) tegen de vergelijkingsgroep weegt zwaarder dan een
trend; de regel "nieuwste cohort wijkt af" slaat alleen aan bij n >= 30 aan beide kanten.

## Draaien

Nodig: [uv](https://docs.astral.sh/uv/) (Python >= 3.13). Eenmalig vanuit de root van deze repo:

```bash
uv sync
uv run playwright install chromium
```

Daarna een PDF per opleiding (A4, in `uit/`; die map staat niet in git):

```bash
uv run svo maak --invoer 1cho.csv --opleiding "M Marketing" [--vorm voltijd] [--uit uit/]
uv run svo maak --invoer 1cho.csv --alle              # alle opleidingen van de instelling in een run
uv run svo maak --invoer 1cho.csv --opleiding "M Marketing" --logo logo.svg   # met logo van de instelling
uv run svo maak --invoer 1cho.csv --opleiding "M Marketing" --voorbeeld   # ook een kopie in voorbeelden/ (of --voorbeeld MAP)
```

Het 1CHO-bestand wordt een keer gelezen en een browser maakt alle PDF's.

### Demodata

```bash
uv run svo demodata --uit data/demo/   # DEMO_wo_99DU_1cho.csv en DEMO_hbo_99DH_1cho.csv
```

Maakt twee verzonnen 1CHO-bestanden: een universiteit (wo-bachelors en -masters) en een hogeschool
(hbo-bachelors, ook deeltijd, Ad's en hbo-masters). Deterministisch (vaste seed), gekalibreerd op landelijke
cijfers; bronnen en doelwaarden in [`docs/demodata.md`](docs/demodata.md). De bestanden zijn ~50 MB elk en staan
daarom niet in git: maak ze wanneer je ze nodig hebt. De goldens in `tests/` gebruiken nog het oude demobestand
uit [staat-van-onderwijsinstelling](https://github.com/cedanl/staat-van-onderwijsinstelling)
(`data/EV299XX24_DEMO_enriched.csv`, via `SVO_DEMO`).

Overige commando's:

```bash
uv run svo bereken --invoer 1cho.csv --opleiding "M Marketing"   # alleen het datamodel: uit/<slug>.json en uit/data.js
uv run svo preview uit/factsheet_m-economie.pdf <map-voor-png>  # PNG per pagina, voor een visuele controle
uv run svo ververs-studielast                                    # DUO-studielasttabel opnieuw ophalen (zie Studielast)
uv run pytest                                                    # SVO_DEMO = pad naar het demobestand
uv run ruff check
```

Onderdelen:

- `src/svo/` rekent (inlezen, `cohort.py` met de definities, `studielast.py`, `regels.py`, `blokken.py`)
  en rendert (`render.py`). `tests/test_pariteit.py` vergelijkt de uitvoer met `tests/golden/`.
- `src/svo/factsheet.html` is het template. Het bevat geen opleidingsspecifieke tekst; de data komt als
  `window.D` de pagina in. Het template zet `window.klaar = true` zodra fonts, titels en grafieken klaar zijn;
  `svo maak` wacht daarop (geen tijdbudget).
- `src/svo/assets/` bevat de Npuls-assets die het template gebruikt (logo, CC-icoon, illustraties,
  `npuls.css`); bron en licentie in `BRON.md`. Deze map valt niet onder de MIT-licentie (zie Licentie). `NPULS_ASSETS_DIR` wijst naar een andere map met dezelfde indeling.
- Lettertype: Plus Jakarta Sans (SIL Open Font License 1.1) staat in `src/svo/assets/fonts/` en gaat mee in het
  wheel. Renderen vraagt geen internet: `svo maak` blokkeert netwerkverzoeken en geeft een fout als het font niet laadt.
- Logo van de instelling (optioneel): `--logo PAD` of `SVO_LOGO` (png, jpg of svg, maximaal 2 MB). Het staat in een
  witte kaart op pagina 1 en rechts in de kop van pagina 2 tot en met 4; zonder logo staat alleen de naam.

## Studielast (nominale duur)

`src/svo/data/studielast_croho.csv` (package-data, zit in het wheel) is een uittreksel uit **DUO Open Onderwijsdata, Overzicht Erkenningen ho**
(`overzicht-erkenningen-ho`), licentie **CC-BY 4.0**, opgehaald op 30 november 2026. Per CROHO-code
(`ERKENDEOPLEIDINGSCODE` = `opleiding_actueel_equivalent` in 1CHO): niveau, vorm, studielast (EC) en
de geldigheidsperiode. Opnieuw ophalen: `uv run svo ververs-studielast` (schrijft naar het bronbestand in de repo; bij een geinstalleerd pakket geef je `--uit` op; via de CKAN-API;
draait niet automatisch, zodat renderen offline werkt).

- Nominale duur = studielast / 60 jaar (dus × 12 maanden).
- Per code en vorm geldt het record dat loopt op 1 september van het cohortjaar; zonder geldig record het meest recente.
  Records met dezelfde studielast zijn samengevoegd tot één periode.
- Het niveau uit de tabel (HBO-AD, HBO-BA, WO-BA, HBO-MA, WO-MA) bepaalt het opleidingstype als de code er staat.
- Staat de code er niet in, dan geldt de standaard per type (Ad 2, hbo-bachelor 4, wo-bachelor 3,
  master `MASTER_NOMINAAL_STANDAARD_JAREN` = 3 jaar). De factsheet meldt dat dan op de cover en in de bijlage.

## Afwijkingen van de package-definities

| Onderwerp | Package nu | Factsheet |
|---|---|---|
| Cohort | eerstejaars-instelling | eerstejaars-**opleiding**: hoofdinschrijving, `verblijfsjaar_actuele_opleiding_instelling == 1`, geen schakelprogramma, per vorm. Masters tellen zo ook doorstromers uit de eigen bachelor mee. |
| Uitval | afgeleid uit de laatste inschrijving ooit; terugkeerders ontbreken nog in recente cohorten, waardoor de uitval in recente cohorten kunstmatig stijgt | **vaste horizon**: niet ingeschreven bij de instelling op 1 oktober van jaar 2 en geen diploma. Master: gestopt zonder diploma binnen nominaal + 1. |
| Rendement-waarneembaarheid | een cohort te vroeg waarneembaar (diplomajaar = beginjaar van het studiejaar) | waarneembaar als instroomjaar + k <= laatste jaar in de data. Vensters per type (wo-ba 3/4/5, KPI herinschrijvers 4; master nominaal en nominaal + 1). |
| Switch en doorstroom | bachelor -> master telt als switch en als "diploma elders" | switch = **zelfde niveau** binnen 1 jaar; bachelor -> master is **doorstroom**; "diploma elders" alleen op hetzelfde niveau. |
| Opleidingscode | soms `opleidingscode`, soms het equivalent | overal `opleiding_actueel_equivalent` (CROHO). |
| Vergelijkingsgroep | "instelling" | zelfde type, zelfde nominale duur, zelfde vorm, zonder de opleiding zelf. |
| Nominale duur | niet aanwezig | DUO-studielast (zie hierboven). |

Verder: geen vo-blokken voor masters. Privacy: een percentage staat er vanaf n = 10 (ook als teller of complement
kleiner is, bijv. doorstroom); kleinere groepen en cellen staan er niet. In stapelbalken en op de groepenpagina gaat een
kleine groep samen met een verwante groep (bijv. gewisseld + nog in de opleiding = "studeert nog"), van fijn naar
grof; `regels.kies_indeling` neemt de eerste indeling waarin met een exacte toets geen som onder 10 af te leiden is uit
het totaal, de segmenten en de sommen die elders in het factsheet staan. Gepoolde vensters (3 cohorten samen) en
gemiddelden laten cohorten onder 10 weg en noemen de cohorten die meetellen. Eén vensterconventie (nieuwste cohort per
indicator, met jaar en n, plus de laatste 3 cohorten samen als context); sparklinepunten onder 10 ontbreken.

**Tussen factsheets** (`--alle`): de vergelijkingsgroep is "de instelling zonder deze opleiding". Telt de vergelijking
een cel mee die een andere opleiding Z zelf verbergt, dan volgt die cel uit twee factsheets (vergelijking van X min
vergelijking van Y = eigen cijfer van Y min dat van X) of uit de vergelijking min wat de anderen wel tonen. Daarom telt
de vergelijking **per getal alleen de opleidingen die dat getal zelf tonen**, in teller én noemer: per groep in de
samenstelling (19-jarigen: alleen opleidingen die hun 19-jarigen apart tonen; "overig": alleen opleidingen die alle
rijen van deze opleiding tonen), per stapelbalk de opleidingen die die indeling zelf tonen (de fijnste indeling die
minstens twee derde van de studenten telt), per cohort en indicator de opleidingen met n >= 10. Elke andere opleiding
telt met de cohorten uit haar eigen factsheet. Zo is elk getal van de vergelijking na te rekenen uit de andere
factsheets en voegt het niets toe, ook niet in combinatie. Prijs: een groep die bijna overal klein is (bijv. havo bij
Ad's) heeft soms geen vergelijking ("–"), en het aandeel geldt voor de opleidingen die de groep tonen. De exacte toets
in `tests/test_tussen_factsheets.py` rekent op de demobestanden elke vergelijking na uit wat de andere factsheets tonen.

## Voorbeelden

`voorbeelden/` bevat vier factsheets uit de demodata (de cijfers zijn niet echt), één per niveau:
B Informatica en M Economie (Demo-universiteit), B HBO-ICT en Ad Ondernemen (Hogeschool Demo). Opnieuw maken:

```bash
uv run svo demodata
uv run svo maak --invoer data/demo/DEMO_wo_99DU_1cho.csv --opleiding "B Informatica" --opleiding "M Economie" --voorbeeld
uv run svo maak --invoer data/demo/DEMO_hbo_99DH_1cho.csv --opleiding "B HBO-ICT" --opleiding "Ad Ondernemen" --voorbeeld
```

## Licentie

De code is MIT (`LICENSE.md`). `src/svo/assets/` is hier **uitgezonderd**: dat is Npuls-huisstijl uit de
publieke release `npuls-assets-v0.3.0` van cedanl/.github (de vormen zijn CC BY-SA 4.0), zie `src/svo/assets/BRON.md`.
De studielasttabel is CC-BY 4.0 (DUO).
