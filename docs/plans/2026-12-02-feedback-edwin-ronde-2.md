# Plan: feedback Edwin ronde 2 (consistent, instelling, rustig, begrijpelijk)

**Aanleiding:** feedback Edwin op de 4-paginaversie (PR #3), 2 december 2026:
- De tegels op pagina 1 moeten consistent zijn in wat ze laten zien: instroom heeft nu geen balk
  opleiding tegen alle wo-bachelors, de andere drie wel.
- Het moet helder zijn dat de vergelijking **alle wo-bachelors van deze instelling** is.
- Functionaliteit om het **logo van de instelling** te tonen; de instelling is hier van belang.
- Pagina 3 is te druk.
- Toegankelijkheid van de beelden: begrijpt een opleidingsmanager het plaatje?
- Privacyfix (status/herkomst) is akkoord. Aslam: lettertype moet openlijk beschikbaar zijn. Lat: 10/10.

**Doelgroep:** opleidingsmanagers (geen statistici), voor accreditatie, zelfevaluatie en jaargesprek.
Elk beeld moet zonder uitleg te lezen zijn: de kop zegt wat je ziet, de getallen staan bij de balken.

## Ontwerpbesluiten (keuze Claude, Aslam liet de keuze vrij)

### 1. Lettertype: Plus Jakarta Sans, in de repo
- General Sans (ITF Free Font License) mag niet herverspreid worden en vraagt internet. Weg.
- **Plus Jakarta Sans** (Tokotype, SIL Open Font License 1.1) is al het tweede Npuls-lettertype in
  `npuls.css`, staat op Google Fonts en mag in de repo en het wheel.
- Variabel fontbestand (`PlusJakartaSans[wght].ttf`, plus italic als het gebruikt wordt) uit
  `github.com/google/fonts/tree/main/ofl/plusjakartasans` naar `src/svo/assets/fonts/`, met `OFL.txt`.
- `@font-face` lokaal in het template; geen netwerkverzoek meer bij renderen (ook niet naar Fontshare
  of Google Fonts via `npuls.css`). De offline-waarschuwing in `svo maak` vervalt of wordt een fout
  als het lokale font niet laadt. Cijfers in tabellen: `font-variant-numeric: tabular-nums`.
- `BRON.md`, README en wheel-packaging bijwerken (fontbestanden als package-data).

### 2. Vergelijkingsgroep heet overal naar de instelling
- Tekst (koppen, "Wat valt op", noten, bijlage): **"alle wo-bachelors van {instelling}"** (en zo voor
  hbo-bachelors, Ad, masters; `{instelling}` = `inst_naam`, nooit de BRIN-code alleen).
- Label bij balken (kort): **"deze opleiding"** en **"alle wo-bachelors {instelling}"**; label mag
  afbreken op twee regels, getal blijft rechts uitgelijnd. Test met een lange naam
  ("Hogeschool van Arnhem en Nijmegen") dat niets overloopt.
- Noot pagina 1: "Vergelijking: alle wo-bachelors van {instelling} (voltijd), zonder deze opleiding."

### 3. Logo van de instelling (optioneel)
- `svo maak --logo PAD` (png, jpg of svg; ook env `SVO_LOGO`). Het bestand gaat als data-URI de pagina in.
- Plek: pagina 1 in een witte kaart linksboven boven de instellingsnaam (de bogen rechts blijven vrij);
  pagina 2-4 rechts in de kop naast de instellingsnaam. Hoogte vast (bijv. 10 mm cover, 7 mm kop),
  breedte volgt, `alt` = instellingsnaam.
- Zonder logo: alleen de naam, zoals nu. Fout bij een onleesbaar bestand: duidelijke melding.
- Test: render met een demo-logo (zelf gemaakt SVG, geen echt instellingslogo) en zonder.

### 4. Pagina 1: vier tegels met precies dezelfde opbouw
Elke tegel, ook instroom, van boven naar beneden:
1. kop (indicator), 2. pil "Cohort JJJJ · n = …", 3. groot getal (nieuwste cohort),
4. **twee balken**: deze opleiding / alle wo-bachelors {instelling}, met het getal erachter,
5. sparkline met begin- en eindjaar en eindwaarde, 6. regel "t.o.v. gemiddelde 3 cohorten ervoor",
7. voetregel met de 3 cohorten samen.
- **Instroom:** groot getal = aantal eerstejaars. Balken = **groei t.o.v. gemiddelde 3 jaar ervoor**
  (opleiding +30%, alle wo-bachelors {instelling} −10%), met een nullijn zodat min en plus zichtbaar
  zijn; boven de balken het kleine label "groei t.o.v. gemiddelde 3 jaar ervoor". Voetregel: "Cohorten
  2021–2023 samen: … eerstejaars".
- Zelfde hoogtes en uitlijning in alle tegels (balken, sparkline en voetregel op dezelfde hoogte).

### 5. Pagina 3: vier blokken, elk één beeld
| Blok | Beeld | Vervalt |
|---|---|---|
| **Na 1 jaar** | Stapelbalk "Waar staat cohort JJJJ na 1 jaar?": nog in de opleiding (of diploma) / gewisseld / gestopt; twee balken: deze opleiding en alle wo-bachelors {instelling}. | Losse tegels uitval en switch (staan op pagina 1); uitkomst per vooropleiding (vooropleiding staat als groep op pagina 4) |
| **Na nominaal + 1** | Zelfde vorm stapelbalk "Waar staat cohort JJJJ na 4 jaar?": diploma / nog bezig / ander niveau / gestopt. | — |
| **Rendement** | Eén beeld "Hoeveel procent heeft een diploma na 3, 4 en 5 jaar?": per venster twee balken (opleiding, vergelijking), cohortjaar per venster erbij. | Drie losse tegels met sparklines (trend staat in de tabel op pagina 4) |
| **Doorstroom** | Tegel in dezelfde opbouw als pagina 1 (groot getal + twee balken). | — |
- Kop van elk blok = het antwoord, en past bij wat het beeld laat zien (de kop "Diploma binnen 4 jaar
  (herinschrijvers): 32%" boven tegels van alle eerstejaars was inconsistent).
- Master: zelfde principe, maximaal 4 beelden (studieduur, status, rendement, gestopt); geen
  eerstejaarsblok en geen doorstroom.
- "overig" in stapelbalken heet "overig (kleine groepen samen)" in de legenda; segmentlabels in de
  balk, kleine segmenten (< 8%) krijgen het label erboven of ernaast, nooit onleesbaar of weg.

### 6. Pagina 4 groepen: geen intervalplot meer
- Per vaste vergelijking één rij: twee korte balken (groep A, groep B) met percentage en n, en rechts
  het oordeel in woorden: "**18 pp meer uitval**" of "**geen duidelijk verschil**" (was "niet zeker").
- Het 95%-interval verdwijnt uit het beeld; de regel blijft in de bijlagetekst. Kop blijft het
  grootste verschil in gewone taal.

### 7. Toegankelijkheid (begrijpelijk én technisch)
- **Begrijpelijk:** elke grafiek heeft een kop die de vraag beantwoordt, directe labels (geen losse
  legenda als het ook in de balk kan), geen jargon in koppen ("pp" alleen met "procentpunt" de eerste
  keer per pagina, geen "BI" buiten de bijlage).
- **Lettergrootte:** niets kleiner dan 7 pt (noten nu 6,5 pt).
- **Contrast:** tekst WCAG AA (4,5:1); tekst in gekleurde segmenten wit of zwart op basis van contrast.
  Betekenis nooit alleen via kleur: segmentlabels en balklabels staan erbij.
- **PDF:** `lang="nl"`, documenttitel = "Factsheet {opleiding} · {instelling}", Playwright
  `page.pdf(tagged=True, outline=True)` voor een getagde PDF; elke SVG-grafiek `role="img"` met een
  `aria-label` die de kern in één zin zegt; decoratieve illustraties en bogen `aria-hidden="true"`.

## Niet in scope
- Nieuwe indicatoren of definities, andere regels voor "Wat valt op" (behalve tekstlabels).
- Privacylogica (akkoord); wel: nieuwe beelden gebruiken dezelfde onderdrukte cijfers.

## Klaar als
- 3 voorbeeld-PDF's (IBA, tandheelkunde, master marketing) opnieuw gemaakt, plus één testrender met
  demo-logo en lange instellingsnaam; alles past op 4 pagina's, niets overloopt.
- Visuele controle per pagina (PNG via `svo preview`) tegen de punten hierboven.
- `uv run pytest` en `uv run ruff check` groen; goldens alleen bijgewerkt waar labels bewust veranderen.
- Renderen werkt zonder internet (netwerkverzoeken geblokkeerd in een test).
