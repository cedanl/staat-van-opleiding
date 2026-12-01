# Plan: factsheet van 6 naar 4 pagina's, nieuwste cijfers voorop

**Aanleiding:** feedback Edwin (1 december 2026): less is more. Niet 6 plaatjes maar 4. De trend is niet
de focus; een trend mag zichtbaar zijn, maar de nieuwste cijfers zijn het meest relevant.

**Aanname:** "6 plaatjes" = 6 pagina's. Pagina 1 heeft nu ook 6 beelden (4 tegels + 2 trendgrafieken);
dit plan brengt beide terug naar 4, dus het klopt in beide lezingen.

## Ontwerpregels

1. **4 pagina's**, voor bachelor, Ad en master gelijk (master: geen eerstejaarsblok, die ruimte gaat naar studiesucces).
2. **Maximaal 4 beelden per pagina.**
3. **Nieuwste cijfer is het grootste element** van elk blok: laatste waarneembare cohort, met n en de vergelijkingsgroep ernaast.
4. **Trend alleen als sparkline** (klein, zonder as) plus één regel "t.o.v. gemiddelde 3 cohorten ervoor". Geen grote lijngrafieken meer.
5. Gepoolde 3-cohortcijfers blijven, maar als kleine context onder het nieuwste cijfer (niet meer als hoofdcijfer in regels en koppen).
6. Privacy (n < 10), regels (n >= 30, 95%-BI) en definities blijven gelijk.

## Nieuwe indeling

| Pagina | Inhoud (max 4 beelden) | Weg of verplaatst |
|---|---|---|
| **1 Samenvatting** | 4 tegels: instroom, uitval na 1 jaar, diploma binnen nominaal+1, switch (master: doorstroom/gestopt). Per tegel: nieuwste cijfer groot, balk opleiding vs. vergelijking, sparkline. Rechts "Wat valt op" (max 3). | 2 grote trendgrafieken weg |
| **2 Instroom** | (1) nieuwste cohort + sparkline volume; (2) samenstelling nieuwste cohort vs. vergelijkingsgroep (vooropleiding, geslacht, leeftijd, herkomst in één beeld); (3) woonplaats. | "2019–2023 vs. 2014–2018" wordt "nieuwste cohort vs. vergelijking"; ervaring in het ho naar bijlage-tabel |
| **3 Studiesucces** | (1) eerste jaar: uitval en switch nieuwste cohort + uitkomst per vooropleiding; (2) status op nominaal+1 voor het nieuwste waarneembare cohort (één stapelbalk opleiding vs. vergelijking i.p.v. 10 cohortstapels); (3) rendement 3/4/5 jaar als staafjes nieuwste cohort (i.p.v. 3 lijngrafieken); (4) doorstroom naar master. | Vroeg stoppen wordt één zin bij uitval; studieduur naar bijlage |
| **4 Groepen en bijlage** | (1) groepen: één compacte forest-plot met de 5 vaste vergelijkingen; (2) kengetallen per cohort (alleen deze opleiding, laatste 6 cohorten, vergelijkingsgroep als één regel "gemiddeld"); (3) definities en regels in kleine tekst. | Tweede kengetallentabel (vergelijkingsgroep per cohort) weg |

## Regels ("Wat valt op")

- Gewichten verschuiven naar **afwijking nu** (nieuwste cohort / laatste 3 vs. vergelijkingsgroep); trendregels ("verandert") krijgen lager gewicht.
- Nieuwe regel "nieuwste cohort wijkt af" alleen als n >= 30; anders valt hij terug op de pool. Twijfel: één cohort is vaak klein en ruisig, dan slaat de regel zelden aan.

## Twijfels (beslissen met Edwin)

- **"Nieuwste" verschilt per indicator:** instroom 2023, uitval cohort 2022, rendement 4 jaar cohort 2019. Op de tegel staat het jaar dus groot erbij. Alternatief voor rendement: diploma's in het laatste studiejaar (jaarperspectief) i.p.v. cohort; dat is een nieuwe definitie.
- **Bijlage naar online:** definities en regels kunnen ook naar een webpagina/README met een link, dan krijgt pagina 4 meer ruimte voor groepen.
- **Groepen houden?** Kansengelijkheid is een eigen pagina waard voor accreditatie; als Edwin het minder belangrijk vindt, kan het in de bijlage.

## Uitvoering

Volgt na of tegelijk met het Python-plan (`2026-12-01-python-pipeline.md`), zie de keuze daar.

| Taak | Wat | Model |
|---|---|---|
| A1 | Schets van de 4 pagina's (HTML, demodata), 1 opleiding, ter controle aan Edwin | Sonnet |
| A2 | Rekenlaag: velden voor nieuwste cohort per tegel, sparklinereeksen, samenstelling vs. vergelijking, status/rendement nieuwste cohort, nieuwe gewichten | Sonnet |
| A3 | Template: paginalogica naar 4, nieuwe beelden (sparkline, staafjes, één stapelbalk, compacte forest-plot), oude grafieken weg | Sonnet |
| A4 | Render 3 testopleidingen (wo-ba, hbo-ba of Ad, master), visueel nakijken op overlap en lege blokken | Haiku |
| A5 | Eindreview: definities ongewijzigd, privacy, teksten kloppen met getallen | Opus |

**Klaar als:** 3 voorbeeld-PDF's van 4 pagina's in `voorbeelden/`, elk blok met nieuwste cijfer groot, geen grote trendgrafieken, Edwin akkoord.
