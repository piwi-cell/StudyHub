"""Lokale HTML-Datei mit dem installierten Chrome als PDF drucken (Klausurbögen, korrigierte Klausuren).

Eigener kurzer Browserlauf ohne Profil und ohne Netz. Fehlt Chrome, lädt Playwright einmalig Chromium nach.
"""

import subprocess
import sys
from pathlib import Path

import core

TIMEOUT = 60_000


class PdfError(Exception):
    pass


def _browser(playwright):
    options = {"headless": True, "chromium_sandbox": sys.platform == "darwin"}
    for attempt in ({"channel": "chrome"}, {}):
        try:
            return playwright.chromium.launch(**attempt, **options)
        except Exception as error:
            reason = str(error).splitlines()[0]
    core.log(f"Klausur-PDF: Chrome nicht nutzbar ({reason}), lade Chromium")
    done = subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], capture_output=True, text=True)
    if done.returncode:
        raise PdfError("Für die PDF wird Google Chrome gebraucht. Bitte installieren und erneut versuchen")
    return playwright.chromium.launch(**options)


def render(source: Path, target: Path, result: str = "null") -> object:
    """Druckt `source` nach `target` (A4, Ränder aus dem CSS). Liefert den Wert des JavaScript-Ausdrucks `result`."""
    from playwright.sync_api import Error, sync_playwright

    try:
        with sync_playwright() as playwright:
            browser = _browser(playwright)
            try:
                context = browser.new_context(offline=True)
                page = context.new_page()
                page.goto(source.resolve().as_uri(), wait_until="load", timeout=TIMEOUT)
                value = page.evaluate(result)
                data = page.pdf(prefer_css_page_size=True, print_background=True)
            finally:
                browser.close()
    except Error as error:
        raise PdfError(f"Die PDF ließ sich nicht erzeugen: {str(error).splitlines()[0]}") from None
    part = target.with_suffix(".teil")
    part.write_bytes(data)
    part.replace(target)
    return value
