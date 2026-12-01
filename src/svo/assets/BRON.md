# Bron en licentie van de assets

Uittreksel uit het **Npuls-assetpakket 0.3.0** (cedanl/.github, release `npuls-assets-v0.3.0`,
lokaal `~/.cache/ceda/npuls-assets/0.3.0/`). Alleen de bestanden die `factsheet.html` echt laadt:

- `web/npuls.css` (gegenereerd uit design-tokens; laadt General Sans via Fontshare en Plus Jakarta Sans via Google Fonts)
- `logos/npuls-logo-horizontaal-zwart.png`
- `vormen/cc-by-sa.svg`
- `illustraties/`: `onderwijsaanbod`, `locatie`, `scan-vergrootglas`, `afstudeerhoed`, `kalender` (alle `.svg`)

De vorm "bogen" staat als SVG-pad in het template zelf (bron: `vormen/bogen.svg`, CC BY-SA 4.0).

**Licentie:** het assetpakket noemt zelf geen licentie per bestand; alleen de vormen zijn elders als
CC BY-SA 4.0 aangemerkt. Logo en illustraties zijn Npuls-huisstijl: gebruik ze voor Npuls/CEDA-uitingen
(te bevestigen bij Npuls voordat de repo publiek wordt).

**Lettertype:** er staan bewust geen fontbestanden in de repo. General Sans (Fontshare, ITF Free Font
License) wordt bij het renderen via Fontshare geladen. Lukt dat niet (offline), dan valt de pagina terug op
Plus Jakarta Sans of een systeemfont en meldt `svo maak` een waarschuwing.

Override: zet `NPULS_ASSETS_DIR` op een map met dezelfde structuur (bijv. het volledige pakket).
