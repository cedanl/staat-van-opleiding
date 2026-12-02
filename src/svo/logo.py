"""Optioneel instellingslogo: een png-, jpg- of svg-bestand wordt een data-URI voor het template."""

from __future__ import annotations

import base64
from pathlib import Path

TYPEN = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml"}
MAX_BYTES = 2_000_000


def logo_data_uri(pad: str | Path) -> str:
    """Lees het logo en geef een data-URI; een duidelijke ValueError als het bestand niet bruikbaar is."""
    pad = Path(pad)
    mime = TYPEN.get(pad.suffix.lower())
    if mime is None:
        raise ValueError(f"Logo {pad}: gebruik een png-, jpg- of svg-bestand.")
    try:
        data = pad.read_bytes()
    except OSError as e:
        raise ValueError(f"Logo {pad} is niet te lezen ({e.strerror or e}).") from e
    if not data:
        raise ValueError(f"Logo {pad} is leeg.")
    if len(data) > MAX_BYTES:
        raise ValueError(f"Logo {pad} is groter dan {MAX_BYTES // 1_000_000} MB.")
    ok = {
        "image/png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": data.startswith(b"\xff\xd8\xff"),
        "image/svg+xml": b"<svg" in data[:4096].lower(),
    }[mime]
    if not ok:
        raise ValueError(f"Logo {pad} is geen geldig {pad.suffix.lower().lstrip('.')}-bestand.")
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
