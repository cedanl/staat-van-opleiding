# Bron en licentie van de assets

Uittreksel uit het **Npuls-assetpakket 0.3.0** (cedanl/.github, release `npuls-assets-v0.3.0`,
lokaal `~/.cache/ceda/npuls-assets/0.3.0/`). Alleen de bestanden die `factsheet.html` echt laadt:

- `web/npuls.css` (gegenereerd uit design-tokens; laadt General Sans via Fontshare en Plus Jakarta Sans via Google Fonts)
- `logos/npuls-logo-horizontaal-zwart.png`
- `vormen/cc-by-sa.svg`
- `illustraties/`: `onderwijsaanbod`, `locatie`, `scan-vergrootglas`, `afstudeerhoed`, `kalender` (alle `.svg`)

De vorm "bogen" staat als SVG-pad in het template zelf (bron: `vormen/bogen.svg`, CC BY-SA 4.0).

**Licentie:** deze bestanden vallen niet onder de MIT-licentie van de code (zie `LICENSE.md`). Het is
Npuls-huisstijl; de bron is de publieke release `npuls-assets-v0.3.0` van cedanl/.github. Het assetpakket
noemt zelf geen licentie per bestand; alleen de vormen zijn als CC BY-SA 4.0 aangemerkt. Gebruik logo en
illustraties voor Npuls/CEDA-uitingen.

**Lettertype:** er staan bewust geen fontbestanden in de repo. General Sans (Fontshare, ITF Free Font
License) wordt bij het renderen via Fontshare geladen. Lukt dat niet (offline), dan valt de pagina terug op
Plus Jakarta Sans of een systeemfont en meldt `svo maak` een waarschuwing.

Override: zet `NPULS_ASSETS_DIR` op een map met dezelfde structuur (bijv. het volledige pakket).
