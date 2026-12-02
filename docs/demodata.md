# Demodata: twee verzonnen instellingen

`uv run svo demodata --uit data/demo/` maakt twee 1CHO-bestanden (`;`-gescheiden, alle kolommen die
`inlezen.py` leest), met een vaste seed:

| Bestand | Instelling | Opleidingen |
|---|---|---|
| `DEMO_wo_99DU_1cho.csv` | Demo-universiteit (`99DU`) | 18 wo-bachelors (11 tot ~400 eerstejaars, waarvan 3 onder 30), 12 wo-masters (8 van 60 EC, 4 van 120 EC; 1 onder 30) |
| `DEMO_hbo_99DH_1cho.csv` | Hogeschool Demo (`99DH`) | 18 hbo-bachelors (4 ook in deeltijd), 3 Ad's, 3 hbo-masters (deeltijd, 60 EC) |

Alles is verzonnen: geen echte personen of studentdata, geen bestaande instelling of BRIN (`99DU`, `99DH` en
de herkomstcodes `99X.` bestaan niet). Opleidingsnamen zijn generiek. De CROHO-codes staan in
`src/svo/data/studielast_croho.csv` met het juiste niveau en de juiste studielast in alle jaren 2008-2024
(`tests/test_demodata.py` controleert dat); de koppeling van code en naam is verzonnen. Elke factsheet uit deze
bestanden draagt de markering "Voorbeeld met demodata: cijfers zijn niet echt" (de bestandsnaam bevat `DEMO`).

De bestanden zijn elk ~50 MB (cohorten 2011-2024, ~150.000 inschrijvingen); ze staan daarom niet in git maar
worden bij gebruik gemaakt (~10 s).

## Hoe de generator werkt

Per opleiding staan parameters in `src/svo/demodata.py` (instroom, groei, uitval uit het ho, switch naar een andere
instelling, switch binnen de instelling, rendement van doorstudeerders, aandeel vrouwen en internationale studenten,
trend). Per student:

- **Persoon**: geslacht, vooropleiding (DUO-omschrijving), eindcijfer vo, leeftijd, internationaal/EER, postcode
  (regionale concentratie: de universiteit rond 35xx, de hogeschool rond 56xx) en een verborgen aanleg die
  samenhangt met het eindcijfer.
- **Na 1 jaar**: uitval uit het ho, vertrek naar een andere instelling, switch naar een andere opleiding van de
  instelling (de student is daar eerstejaars opleiding) of doorstuderen. Kansen hangen af van vooropleiding, geslacht,
  aanleg, cohort (trend per opleiding, minder uitval in de coronacohorten 2019-2020) en ruis.
- **Daarna**: diploma binnen de nominale duur, een jaar later, nog later, of alsnog gestopt.
- **Doorstroom**: wo-bachelors naar masters van de eigen universiteit (direct of na een tussenjaar), Ad's naar een
  verwante hbo-bachelor, een enkele hbo-bachelor naar een hbo-master. Masters krijgen daarnaast instroom van andere
  instellingen (`hoogste_vooropleiding_binnen_het_ho` 906 of 804) en uit het buitenland.
- **Opvallend** (zodat "Wat valt op" iets te melden heeft): o.a. B Informatica (nieuwste cohort veel meer uitval),
  B Data Science (instroom groeit hard), B International Business (hoger rendement), B Rechtsgeleerdheid (mannen
  vallen vaker uit), M Economie (minder vaak op tijd klaar), B HBO-ICT (mbo'ers vallen vaker uit), B Leraar
  Basisonderwijs (nieuwste cohort meer uitval), B Communicatie (nieuwste cohort meer switch), B Fysiotherapie (hoog
  rendement), Ad Ondernemen (groeiende instroom). Andere opleidingen liggen rond het gemiddelde.

## Definities: landelijk tegen factsheet

Landelijke cijfers tellen uitval **uit het hoger onderwijs**; de factsheet telt uitval **uit de instelling**
(niet meer ingeschreven bij de instelling op 1 oktober van jaar 2 en geen diploma). Wie naar een andere instelling
switcht, is in het 1CHO-bestand van de instelling dus uitval. Daarom:

- uitval (factsheet) ≈ landelijke uitval + switch naar een andere instelling;
- switch (factsheet) = alleen switch binnen de instelling (landelijke switch telt ook andere instellingen);
- rendement (factsheet) = diploma bij de instelling (landelijk: diploma ergens in het ho).

Per opleiding ligt de landelijke uitval (parameter `uitval`) tussen 4 en 14% (wo) en 6 en 15% (hbo).

## Doelwaarden

Gewogen over alle voltijdopleidingen van een type, cohorten vanaf 2014 (instroom: 2020-2024), met de definities
van de factsheet. `tests/test_demodata.py` leest deze tabel en toetst of de demodata binnen de marge ligt.
"Schatting" = geen landelijk cijfer gevonden, of een afleiding van een landelijk cijfer naar de definitie van
de factsheet.

| Sleutel | Indicator (factsheet) | Doel | Marge | Landelijk cijfer en bron |
|---|---|---|---|---|
| `wo_ba.uitval1` | uitval na 1 jaar | 16 | 3 | 8,0% uit het ho + ~9% naar een andere instelling (schatting: ruim de helft van 17,6% switch) [DUO 1.3.1, cohort 2022] |
| `wo_ba.switch1` | switch binnen de instelling na 1 jaar | 8 | 2 | 17,6% switch in het ho (schatting: ~45% binnen de instelling) [DUO 1.3.1] |
| `wo_ba.rend_herinschr` | diploma binnen 4 jaar, herinschrijvers | 68 | 4 | schatting; doel prestatieafspraken 65-75% [UNL/OCW 2012] |
| `wo_ba.rend_kpi` | diploma binnen 4 jaar, alle eerstejaars | 54 | 4 | 59,8% vwo > wo, diploma ergens in het ho, cohort 2020 [DUO 5.5.3]; bij de instelling lager (schatting) |
| `wo_ba.doorstroom` | direct naar een master van de instelling | 45 | 5 | 42,6% direct naar een master van dezelfde instelling, diplomacohort 2021 [DUO 2.2.4] |
| `wo_ba.vo_vwo` | instroom met vwo | 67 | 6 | 51,2% vwo, 7,6% ho (propedeuse), 17,9% buitenlands, 14,5% onbekend (2024) [DUO 5.1.2]; Nederlandse instroom ~90% vwo |
| `wo_ba.vo_havo` | instroom met havo (via een hbo-propedeuse) | 6 | 3 | 7,6% vooropleiding ho (2024) [DUO 5.1.2] |
| `wo_ba.intl` | internationale studenten | 25 | 5 | 29,8% (2024) [DUO 3.1.2]; demo iets lager (Nederlandstalige opleidingen) |
| `wo_ba.vrouw` | vrouwen | 54 | 4 | schatting |
| `wo_ma.rend_nom1` | diploma binnen nominaal + 1 | 79 | 4 | 76,7% eigen opleiding + 1,9% andere opleiding, wo-ba > wo-ma, cohort 2019 [DUO 2.2.8] |
| `wo_ma.rend_nom` | diploma binnen de nominale duur | 41 | 5 | schatting |
| `wo_ma.gestopt` | gestopt zonder diploma binnen nominaal + 1 | 5 | 2.5 | 2,3% uitval + 1,8% switch [DUO 2.2.8] |
| `wo_ma.intl` | internationale studenten | 28 | 6 | 34,1% (2024) [DUO 3.1.4]; demo lager (Nederlandstalige masters) |
| `wo_ma.vrouw` | vrouwen | 55 | 4 | schatting |
| `hbo_ba.uitval1` | uitval na 1 jaar | 20 | 3 | 12,7% uit het ho (cohort 2024) [VH 2025/2026]; 15,9% (cohort 2022) [DUO 1.3.1]; plus ~8% naar een andere instelling (schatting) |
| `hbo_ba.switch1` | switch binnen de instelling na 1 jaar | 10 | 2.5 | 17,5% studiewissel in het ho (cohort 2024) [VH 2025/2026]; schatting ~55% binnen de instelling |
| `hbo_ba.rend_kpi` | diploma binnen 5 jaar, alle eerstejaars | 47 | 4 | 50,8% diploma in het ho, cohort 2020 [VH 2025/2026] |
| `hbo_ba.rend_herinschr` | diploma binnen 5 jaar, herinschrijvers | 64 | 4 | schatting |
| `hbo_ba.vo_havo` | instroom met havo | 55 | 5 | 52,1% (2024) [DUO 5.1.2] |
| `hbo_ba.vo_mbo` | instroom met mbo | 26 | 4 | 23,5% (2024) [DUO 5.1.2] |
| `hbo_ba.vo_vwo` | instroom met vwo | 10 | 3 | 9,8% (2024) [DUO 5.1.2] |
| `hbo_ba.intl` | internationale studenten | 8 | 3 | 11,0% (2024) [DUO 3.1.2]; regionale hogeschool lager |
| `hbo_ba.vrouw` | vrouwen | 53 | 4 | schatting; 57% bij mbo-instroom in voltijd hbo-bachelors [Inspectie Ad 2022] |
| `ad.uitval1` | uitval na 1 jaar | 21 | 4 | 19% uitval in het eerste jaar (2021) [Inspectie Ad 2022] + enkele procenten naar een andere instelling |
| `ad.switch1` | switch binnen de instelling na 1 jaar | 3 | 2 | 6% overstap (2021) [Inspectie Ad 2022]; schatting: de helft binnen de instelling |
| `ad.rend_kpi` | diploma binnen 3 jaar | 47 | 5 | 47%, cohort 2018 [Inspectie Ad 2022] |
| `ad.doorstroom` | direct naar een hbo-bachelor van de instelling | 21 | 6 | ~30% studeert door na de Ad [SEO 2015]; schatting ~20% direct bij de eigen hogeschool |
| `ad.vo_mbo` | instroom met mbo | 56 | 6 | 52,3% (2024) [DUO 5.1.2] |
| `ad.vo_havo` | instroom met havo | 35 | 6 | 33,9% (2024) [DUO 5.1.2] |
| `ad.vrouw` | vrouwen | 46 | 6 | 50% bij mbo-instroom in voltijd Ad's [Inspectie Ad 2022] |

## Groepsverschillen (niet getoetst, wel ingebouwd)

| Effect | Waarde in de generator | Bron |
|---|---|---|
| hbo: uitval uit het ho na 1 jaar naar vooropleiding | relatief risico vwo 0,46, havo 0,90, mbo 1,39 | vwo 5,8%, havo 11,4%, mbo 17,6% bij 12,7% gemiddeld (cohort 2024) [VH 2025/2026] |
| hbo: diploma naar vooropleiding | odds-ratio vwo 1,8 tegen havo en mbo | binnen 5 jaar vwo 66,7%, havo 48,7%, mbo 49,2% (cohort 2020) [VH 2025/2026] |
| hbo: geslacht | mannen 1,25× uitval, vrouwen odds-ratio 1,9 op diploma | uitval mannen 15,0%, vrouwen 10,8%; diploma binnen 5 jaar 41,6% tegen 58,6% [VH 2025/2026] |
| hbo: switch | havisten 1,25× vaker | havisten wisselen het vaakst [VH 2025/2026; DUO 1.4.1] |
| wo: uitval naar vooropleiding | relatief risico havo-route 1,5, buitenlands 1,3, overig 2,0 | vwo > wo 3,8% tegen 8,0% gemiddeld [DUO 1.4.1] |
| coronacohorten | uitval ×0,8 in 2019-2020, ×1,08 in 2021; instroom +8% in 2020 | wo-uitval 6,4% (2019) tegen 8,2% (2018) [DUO 1.3.1] |
| hbo: na 5 tot 8 jaar | wie na 5 jaar nog studeert, slaagt meestal alsnog | 50,8% na 5 jaar, 70,6% na 8 jaar [VH 2025/2026] |

## Bronnen

- [DUO] DUO, *Trendrapport hoger onderwijs 2025* (september 2025), indicatoren 1.3.1, 1.4.1, 2.1.4, 2.2.4, 2.2.8,
  3.1.2, 3.1.4, 5.1.2, 5.5.3. <https://duo.nl/open_onderwijsdata/images/trendrapport-ho-2025.pdf>
- [VH 2025/2026] Vereniging Hogescholen, *Factsheet Studiesucces, uitval en studiewissel 2025/2026* (30 april 2026;
  bron Beleidsbestand ROD 2025). <https://www.vereniginghogescholen.nl/system/knowledge_base/attachments/files/000/001/402/original/factsheet_studievoortgang_2025-2026_final.pdf>
- [Inspectie Ad 2022] Inspectie van het Onderwijs, *Factsheet Associate degree-opleidingen 2017-2021* (juli 2022).
  <https://www.onderwijsinspectie.nl/binaries/onderwijsinspectie/documenten/publicaties/2022/07/14/factsheet-associate-degree-opleidingen-2017-2021/Factsheet+Associate+degree-opleidingen+2017-2021.pdf>
- [SEO 2015] SEO, *Klaar voor de groei: monitor uitrol associate degree* (2015): circa 70% studeert na de Ad niet
  verder (uit de samenvatting in een zoekresultaat; het rapport zelf is niet ingezien). <https://www.rijksfinancien.nl/sites/default/files/extrainfo/ocw/HO/2015_Klaar-voor-de-groei-monitor-uitrol-associate-degree.pdf>
- [UNL/OCW 2012] Prestatieafspraken universiteiten (2012): bachelorrendement herinschrijvers na 4 jaar naar 65-75%
  (Kamerstuk-bijlage, uit een zoekresultaat; actuele landelijke cijfers voor herinschrijvers niet gevonden).
