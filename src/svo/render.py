"""PDF's maken met Playwright (Chromium): een browser voor alle opleidingen.

De data gaat als `window.D` de pagina in (init-script), het template zet `window.klaar = true`
na fonts, `pas()` en tekenen. Geen Chrome-pad, geen tijdbudget.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Self

from .export import naar_json

TEMPLATE = Path(__file__).resolve().parent / "factsheet.html"
TIMEOUT_MS = 60_000


class RenderFout(RuntimeError):
    pass


class Renderer:
    """Context manager: `with Renderer() as r: r.pdf(D, pad)`."""

    def __init__(self, timeout_ms: int = TIMEOUT_MS):
        self.timeout_ms = timeout_ms
        self.geblokkeerd: list[str] = []  # netwerkverzoeken die de pagina deed (hoort leeg te blijven)
        self.waarschuwingen: list[str] = []

    def __enter__(self) -> Self:
        from playwright.sync_api import Error, sync_playwright

        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch()
        except Error as e:
            self._pw.stop()
            raise RenderFout(
                "Chromium start niet. Installeer het met: uv run playwright install chromium\n"
                f"({str(e).splitlines()[0]})"
            ) from e
        return self

    def __exit__(self, *exc) -> None:
        self._browser.close()
        self._pw.stop()

    def _blokkeer(self, route) -> None:
        """Renderen werkt offline: alles wat van het netwerk komt wordt geweigerd en onthouden."""
        self.geblokkeerd.append(route.request.url)
        route.abort()

    def pdf(self, D: dict, pad: str | Path) -> Path:
        """Render `D` naar een A4-PDF op `pad`."""
        from playwright.sync_api import Error as PlaywrightError

        pad = Path(pad)
        pad.parent.mkdir(parents=True, exist_ok=True)
        page = self._browser.new_page()
        page.route(re.compile(r"^(https?|wss?|ftp)://"), self._blokkeer)
        fouten: list[str] = []
        page.on("pageerror", lambda e: fouten.append(str(e)))
        try:
            try:
                page.add_init_script("window.D = " + naar_json(D) + ";")
                page.goto(TEMPLATE.as_uri(), wait_until="domcontentloaded", timeout=self.timeout_ms)
                page.wait_for_function("window.klaar === true", timeout=self.timeout_ms)
            except PlaywrightError as e:  # ook TimeoutError (afgeleide klasse)
                detail = f" Fout in de pagina: {fouten[0]}" if fouten else ""
                raise RenderFout(
                    f"De factsheet werd niet klaar binnen {self.timeout_ms / 1000:.0f} s "
                    f"(window.klaar bleef uit of de pagina laadde niet).{detail}"
                ) from e
            fout = page.evaluate("window.renderfout || null")
            if fout:
                raise RenderFout(f"Fout bij het tekenen van de factsheet: {fout}")
            if not page.evaluate("window.fontOk"):
                raise RenderFout(
                    "Het lettertype Plus Jakarta Sans (src/svo/assets/fonts/) is niet geladen. "
                    "Is het fontbestand aanwezig en onbeschadigd?"
                )
            page.pdf(
                path=str(pad),
                prefer_css_page_size=True,
                print_background=True,
                display_header_footer=False,
                tagged=True,  # getagde PDF (leesvolgorde en structuur voor schermlezers)
                outline=True,  # bladwijzers uit de koppen
            )
        finally:
            page.close()
        return pad


