# Bron en licentie van de assets

Uittreksel uit het **Npuls-assetpakket 0.3.0** (cedanl/.github, release `npuls-assets-v0.3.0`,
lokaal `~/.cache/ceda/npuls-assets/0.3.0/`). Alleen de bestanden die `factsheet.html` echt laadt:

- `web/npuls.css` (gegenereerd uit design-tokens, lokaal aangepast: de `@import`s van Fontshare en Google Fonts zijn weg en het primaire lettertype is Plus Jakarta Sans)
- `fonts/PlusJakartaSans.ttf` en `fonts/OFL.txt` (zie Lettertype)
- `logos/npuls-logo-horizontaal-zwart.png`
- `vormen/cc-by-sa.svg`
- `illustraties/`: `onderwijsaanbod`, `locatie`, `scan-vergrootglas`, `afstudeerhoed`, `kalender` (alle `.svg`)

De vorm "bogen" staat als SVG-pad in het template zelf (bron: `vormen/bogen.svg`, CC BY-SA 4.0).

**Licentie:** deze bestanden vallen niet onder de MIT-licentie van de code (zie `LICENSE.md`). Het is
Npuls-huisstijl; de bron is de publieke release `npuls-assets-v0.3.0` van cedanl/.github. Het assetpakket
noemt zelf geen licentie per bestand; alleen de vormen zijn als CC BY-SA 4.0 aangemerkt. Gebruik logo en
illustraties voor Npuls/CEDA-uitingen.

**Lettertype:** Plus Jakarta Sans (Tokotype, SIL Open Font License 1.1), het variabele fontbestand
`PlusJakartaSans[wght].ttf` uit github.com/google/fonts (`ofl/plusjakartasans`), opgehaald op 2 december 2026, met
`OFL.txt` uit dezelfde map. De OFL staat herverspreiding toe; het fontbestand valt dus niet onder de MIT-licentie en
niet onder het Npuls-assetpakket. General Sans (ITF Free Font License) is bewust niet gebruikt: dat mag niet
herverspreid worden. Het template laadt het font met `@font-face` uit `assets/fonts/`; er gaat geen verzoek naar internet.

Override: zet `NPULS_ASSETS_DIR` op een map met dezelfde structuur (bijv. het volledige pakket).
