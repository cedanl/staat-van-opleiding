"""PNG per pagina van een factsheet-PDF (pypdfium2)."""

from __future__ import annotations

from pathlib import Path


def maak_preview(pdf: str | Path, uit: str | Path, dpi: int = 110) -> list[Path]:
    import pypdfium2 as pdfium

    pdf, uit = Path(pdf), Path(uit)
    uit.mkdir(parents=True, exist_ok=True)
    slug = pdf.stem.removeprefix("factsheet_")
    doc = pdfium.PdfDocument(str(pdf))
    paden = []
    for i, pagina in enumerate(doc, start=1):
        pad = uit / f"{slug}_p{i:02d}.png"
        pagina.render(scale=dpi / 72).to_pil().save(pad)
        paden.append(pad)
    print(f"{pdf.name}: {len(paden)} pagina's")
    return paden
