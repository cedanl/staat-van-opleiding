#!/usr/bin/env bash
# Factsheet renderen: R -> uit/data.js -> factsheet.html -> PDF (headless Chrome).
# Eén template voor elke opleiding.
#   bash factsheet/render.sh "B International Business Administration" ["M Marketing" ...]
# Uitvoer: factsheet/uit/factsheet_<slug>.pdf. Met VOORBEELD=1 ook een kopie in factsheet/voorbeelden/.
# Chrome: zet CHROME als Chrome of Edge ergens anders staat.
set -e
D="$(cd "$(dirname "$0")" && pwd)"; R_ROOT="$(dirname "$D")"; cd "$R_ROOT"
CHROME="${CHROME:-/c/Program Files/Google/Chrome/Application/chrome.exe}"
[ -x "$CHROME" ] || CHROME="/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
mkdir -p "$D/uit"
pad() { if command -v cygpath >/dev/null; then cygpath -m "$1"; else echo "$1"; fi; }
for O in "$@"; do
  SLUG=$(echo "$O" | tr 'A-Z' 'a-z' | sed 's/[^a-z0-9]\+/-/g; s/^-//; s/-$//')
  Rscript "$D/bereken.R" "$O" "$D/uit/data.js" 2>&1 | grep -E "code |regels|Error|Fout" || true
  "$CHROME" --headless=new --disable-gpu --no-pdf-header-footer --allow-file-access-from-files \
    --virtual-time-budget=20000 --run-all-compositor-stages-before-draw \
    --print-to-pdf="$(pad "$D/uit")/factsheet_$SLUG.pdf" "file:///$(pad "$D")/factsheet.html" 2>/dev/null
  echo "PDF: $D/uit/factsheet_$SLUG.pdf"
  if [ "${VOORBEELD:-0}" = 1 ]; then mkdir -p "$D/voorbeelden"; cp "$D/uit/factsheet_$SLUG.pdf" "$D/voorbeelden/"; fi
done
