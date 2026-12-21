"""Zugang zu ecoreps über einen Browser (Playwright): Anmeldung, Abruf der Schnittstelle, PDF-Druck.

Anmeldung wie im ursprünglichen Video-Downloader: Ein Browserfenster mit eigenem Profil öffnet die
Kursseite, man meldet sich dort selbst an. StudyHub sieht kein Passwort. Für den Abruf liest StudyHub
den Zugangstoken der Seite (localStorage „access_token“, Keycloak) und hält ihn nur im Speicher.

Als Browser dient das installierte Google Chrome; fehlt es, Playwrights eigenes Chromium (wird beim
ersten Bedarf einmalig nachgeladen).
"""

import subprocess
import sys
import time
from collections.abc import Callable
from html import escape
from pathlib import Path

import app_platform
import core
from ecoreps import store

SITE = "https://ecoreps.de/courses/course"
API = "https://app.ecoreps.de/v2"
LOGIN_TIMEOUT = 600  # Sekunden, die das Anmeldefenster wartet
PAGE_TIMEOUT = 30  # Sekunden je Versuch, die Kursseite zu laden
# Sekunden zwischen zwei Abrufen (Kapitel und Bilder, etwa 3 je Kapitel). Protokoll-Auswertung Mac 20.12.: Bremsen
# ab etwa 75 Abrufen in einem Schub bzw. 50–180 pro Minute; 26 pro Minute liefen 25 Minuten ohne Bremse; nach rund
# 2.000 Abrufen am Tag über eine Stunde Sperre (eine Beobachtung). 3,5 s ≈ 17 pro Minute. Grenze nennt ecoreps nicht
PAUSE = 3.5
RETRY_WAIT = (60, 15 * 60)  # Sekunden bei HTTP 429 (ecoreps schickt kein Retry-After): erst 1, dann 15 Minuten
MAX_PAUSE = 8.0  # nach jedem 429 verdoppelt sich die Pause zwischen Abrufen bis hierhin (bleibt für den Lauf)
# Sperrt ecoreps länger (Mac 20.12.: ab 14:32 über eine Stunde jeder Abruf 429), pausiert der Lauf und macht dann
# selbst weiter, statt Kapitel für Kapitel ausfallen zu lassen
COOLDOWN = 60 * 60  # Sekunden je weiterer Pause (beobachtet: Sperren von 20 s bis über 1 h)
MAX_COOLDOWNS = 6  # danach gibt der Abruf auf (Stand bleibt gespeichert, nächster Lauf setzt fort)
NETWORK_RETRY_WAIT = 15  # Sekunden vor dem zweiten Versuch nach einem Verbindungsfehler (z. B. ETIMEDOUT)
# Kursseite für Anmeldung und Kursliste, solange noch kein Kurs eingetragen ist. Kursseiten laden auch ohne
# Anmeldung und fragen /v2/profile/me ab; daran erkennt login() die Sitzung (FIMA am Mac geprüft 16./20.12.)
ENTRY_SLUG = "fima"


class EcorepsError(Exception):
    pass


class Forbidden(EcorepsError):
    """HTTP 403: dieser Inhalt ist für das Konto gesperrt (z. B. einzelne Kapitel), die Anmeldung gilt weiter."""

    def __init__(self, message: str = "bei ecoreps gesperrt (HTTP 403), übersprungen"):
        super().__init__(message)


class RateLimited(EcorepsError):
    """ecoreps sperrt auch nach allen Pausen weiter (HTTP 429)."""

    def __init__(self, message: str = "ecoreps sperrt weiter (HTTP 429): später erneut abgleichen"):
        super().__init__(message)


class CourseLocked(EcorepsError):
    """Viele Kapitel hintereinander gesperrt: Zugang zum Kurs abgelaufen, nur Vorschau-Kapitel frei (Mac 21.12.:
    QM und VWL lieferten genau 5 Kapitel, dann nur noch 403). Die Anmeldung selbst gilt weiter."""


class LoginRequired(EcorepsError):
    def __init__(self, message: str = "Bei ecoreps nicht angemeldet: bitte in StudyHub neu anmelden"):
        super().__init__(message)


def profile_dir() -> Path:
    return store.tech_dir() / "profile"


def has_profile() -> bool:
    return profile_dir().is_dir() and any(profile_dir().iterdir())


def install_chromium() -> None:
    core.log("ecoreps: Google Chrome fehlt, lade Chromium für Playwright …")
    result = subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"],
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise EcorepsError("Chromium konnte nicht geladen werden: "
                           + (result.stderr.strip().splitlines() or ["unbekannter Fehler"])[-1])


def _launch(playwright, headless: bool, **options):
    profile_dir().mkdir(parents=True, exist_ok=True)
    chromium = playwright.chromium
    # Playwright startet Chrome sonst mit --no-sandbox: unsicher, und Chrome zeigt im Anmeldefenster eine Warnung
    options = {"headless": headless, "chromium_sandbox": True, **options}
    try:
        return chromium.launch_persistent_context(str(profile_dir()), channel="chrome", **options)
    except Exception as chrome_error:
        if "ProcessSingleton" in str(chrome_error) or "existing browser session" in str(chrome_error):
            raise EcorepsError("Es ist noch ein ecoreps-Fenster von StudyHub offen: bitte schließen und "
                               "noch einmal versuchen") from None
        try:
            return chromium.launch_persistent_context(str(profile_dir()), **options)
        except Exception:
            core.log(f"ecoreps: Chrome nicht nutzbar ({str(chrome_error).splitlines()[0]})")
            install_chromium()
            return chromium.launch_persistent_context(str(profile_dir()), **options)


# Sichtbaren Knopf „Login“ der Kursseite drücken (führt zur Anmeldeseite). True, wenn es ihn gab.
CLICK_LOGIN = """() => {
  const knopf = [...document.querySelectorAll("button, a")].find((e) =>
    /^(login|anmelden|einloggen)$/i.test(e.innerText.trim()) && e.getClientRects().length);
  knopf?.click();
  return Boolean(knopf);
}"""


def _open_course_page(page, slug: str) -> None:
    """Kursseite laden; hängt die Verbindung, einmal neu versuchen statt endlos zu laden."""
    for attempt in (1, 2):
        try:
            # Nicht auf „load“ warten: Während der Anmeldung (Keycloak-Weiterleitung) kommt das Ereignis oft
            # nicht, und Playwright bräche ab, obwohl die Anmeldung gelingt (Mac-Test 16.12.2026).
            page.goto(f"{SITE}/{slug}", wait_until="commit", timeout=PAGE_TIMEOUT * 1000)
            return
        except Exception as error:
            if page.is_closed():
                raise EcorepsError("Anmeldefenster geschlossen") from None
            core.log(f"ecoreps: Kursseite lädt nicht (Versuch {attempt}): {str(error).splitlines()[0]}")
    raise EcorepsError("ecoreps.de antwortet nicht: Internetverbindung prüfen und noch einmal versuchen")


def show_login_window() -> bool:
    """Anmeldefenster nach vorn holen; scheitert das, bleibt es offen und der Hinweis in den Einstellungen gilt."""
    try:
        return app_platform.show_browser(profile_dir())
    except Exception as error:
        core.log(f"ecoreps: Anmeldefenster nicht nach vorn geholt: {error}")
        return False


def login(slug: str, timeout: int = LOGIN_TIMEOUT, progress: Callable[[str], None] = lambda text: None) -> str:
    """Öffnet ein Browserfenster bei ecoreps, geht gleich zur Anmeldeseite und wartet, bis die Anmeldung erkannt
    ist. Gilt die gespeicherte Sitzung noch, schließt sich das Fenster nach wenigen Sekunden von selbst.
    progress(text): Stand für die Oberfläche. Liefert eine gekürzte Nutzerkennung (zur Anzeige)."""
    from playwright.sync_api import sync_playwright

    store._slug(slug)
    progress("Browserfenster öffnet sich …")
    with sync_playwright() as playwright:
        context = _launch(playwright, headless=False, viewport={"width": 1200, "height": 850})
        try:
            page = context.pages[0] if context.pages else context.new_page()
            show_login_window()
            return _wait_for_login(page, slug, timeout, progress)
        finally:
            context.close()


def _wait_for_login(page, slug: str, timeout: int, progress: Callable[[str], None]) -> str:
    state = {"user": "", "clicked": False}

    def on_response(response):
        if response.url.endswith("/v2/profile/me"):
            try:
                state["user"] = str(response.json().get("user_id") or "")
            except Exception:  # Antwort ohne JSON: weiter warten
                pass

    page.on("response", on_response)
    progress("ecoreps lädt …")
    _open_course_page(page, slug)
    for second in range(timeout):
        if page.is_closed():
            break
        try:
            page.wait_for_timeout(1000)
            if state["user"] and not state["user"].startswith("anonymous"):
                page.wait_for_timeout(2000)  # Seite die Sitzung speichern lassen
                core.log("ecoreps: angemeldet")
                store.set_logged_in(True)
                return state["user"][:6] + "…"
            # Nicht angemeldet (anonym): einmal selbst auf „Login“ drücken, danach führt der Mensch
            if not state["clicked"] and (state["user"] or second >= 5) and page.evaluate(CLICK_LOGIN):
                state["clicked"] = True
                progress("Im Browserfenster bei ecoreps anmelden, es schließt sich danach von selbst")
        except Exception:  # Fenster geschlossen oder Seite wechselt gerade
            if page.is_closed():
                break
        if second == 15 and not state["clicked"]:
            progress("Im Browserfenster auf „Login“ klicken und bei ecoreps anmelden")
    raise EcorepsError("Keine Anmeldung erkannt (Fenster geschlossen oder Zeit abgelaufen)")


class Client:
    """Abruf mit gespeicherter Anmeldung; als Kontextmanager benutzen."""

    def __init__(self, slug: str):
        self.slug = store._slug(slug)
        self._playwright = self._context = None
        self._headers: dict[str, str] = {}
        self._pause = PAUSE
        self.stop: Callable[[], bool] = lambda: False  # setzt pipeline.sync_course: Anhalten beendet auch Pausen
        self.notice: Callable[[str], None] = lambda text: None  # Hinweis für die Oberfläche während einer Pause

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        if not has_profile():
            raise LoginRequired()
        self._playwright = sync_playwright().start()
        try:
            self._context = _launch(self._playwright, headless=True)
            token = self._read_token()
        except Exception:
            self.__exit__(None, None, None)
            raise
        if not token:
            self.__exit__(None, None, None)
            raise LoginRequired()
        self._headers = {"Authorization": f"Bearer {token}"}
        return self

    def _read_token(self) -> str | None:
        """Kursseite im Hintergrund laden und den Zugangstoken der Seite lesen (Keycloak erneuert ihn dabei)."""
        page = self._context.new_page()
        try:
            page.goto(f"{SITE}/{self.slug}", wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(1500)
            return page.evaluate("() => localStorage.getItem('access_token')")
        finally:
            page.close()

    def _refresh_token(self) -> bool:
        """Nach HTTP 401 einmal neu lesen: Bei langen Läufen und Pausen läuft der Token ab, die Sitzung gilt weiter."""
        try:
            token = self._read_token()
        except Exception as error:
            core.log(f"ecoreps: Zugangstoken nicht erneuert: {str(error).splitlines()[0] if str(error) else error}")
            return False
        if not token or self._headers.get("Authorization") == f"Bearer {token}":
            return False
        core.log("ecoreps: Zugangstoken erneuert")
        self._headers = {"Authorization": f"Bearer {token}"}
        return True

    def _sleep(self, seconds: float) -> None:
        """Warten, das „Anhalten“ beendet (prüft alle 5 s)."""
        until = time.time() + seconds
        while time.time() < until:
            if self.stop():
                raise EcorepsError("angehalten")
            time.sleep(min(5, max(0.0, until - time.time())))

    def __exit__(self, *_exc):
        if self._context is not None:
            self._context.close()
        if self._playwright is not None:
            self._playwright.stop()
        self._context = self._playwright = None
        self._headers = {}

    def _request(self, url: str):
        try:
            return self._context.request.get(url, headers=self._headers, timeout=60000)
        except Exception as error:  # Verbindung abgebrochen oder Zeitüberschreitung: einmal neu versuchen
            first_line = str(error).splitlines()[0] if str(error) else type(error).__name__
            core.log(f"ecoreps: Verbindungsfehler, neuer Versuch in {NETWORK_RETRY_WAIT} s: {first_line}")
            time.sleep(NETWORK_RETRY_WAIT)
            return self._context.request.get(url, headers=self._headers, timeout=60000)

    def _cooldown(self) -> bool:
        """Lange Pause bei anhaltender Sperre; False, wenn währenddessen angehalten wurde."""
        until = time.time() + COOLDOWN
        self.notice(f"ecoreps sperrt gerade, Pause bis {time.strftime('%H:%M', time.localtime(until))}, "
                    "danach geht es von selbst weiter")
        core.log(f"ecoreps: Sperre hält an, Pause {COOLDOWN // 60} min")
        while time.time() < until:
            if self.stop():
                return False
            time.sleep(min(5, max(0.0, until - time.time())))
        return True

    def _get(self, url: str):
        time.sleep(self._pause)
        response = self._request(url)
        for _round in range(MAX_COOLDOWNS + 1):
            response = self._retry_429(url, response)
            if response.status != 429 or _round == MAX_COOLDOWNS or not self._cooldown():
                break
            response = self._request(url)
        if response.status == 429:
            raise RateLimited()
        if response.status == 401 and self._refresh_token():
            response = self._request(url)
        if response.status == 401:
            raise LoginRequired("ecoreps verweigert den Zugriff: Anmeldung abgelaufen, bitte neu anmelden")
        if response.status == 403:
            raise Forbidden()
        if not response.ok:
            raise EcorepsError(f"ecoreps antwortet mit HTTP {response.status}")
        return response

    def _retry_429(self, url: str, response):
        """Kurze Wartezeiten bei HTTP 429; liefert die letzte Antwort."""
        for wait in RETRY_WAIT:  # gebremst: warten (Retry-After, sonst gestaffelt) und erneut versuchen
            if response.status != 429:
                break
            self._pause = min(self._pause * 2, MAX_PAUSE)  # danach dauerhaft langsamer abrufen
            try:
                wait = min(int(response.headers.get("retry-after", "")), COOLDOWN)
            except ValueError:
                pass
            core.log(f"ecoreps: gebremst (HTTP 429), warte {wait} s")
            self._sleep(wait)
            response = self._request(url)
        return response

    def course(self) -> dict:
        return self._get(f"{API}/content/courses/{self.slug}").json()

    def my_courses(self) -> list[dict]:
        """Kurse des Kontos: /v2/profile/courses (Mac-Probe 20.12.2026). Die Liste enthält auch Angebote
        (active false); isPurchased unterscheidet freigeschaltete von abgelaufenen Kursen."""
        return parse_my_courses(self._get(f"{API}/profile/courses").json())

    def chapter(self, chapter_id: str) -> dict:
        return self._get(f"{API}/content/chapters/{store._id(chapter_id)}").json()

    def image(self, url: str) -> bytes:
        if not url.startswith(f"{API}/media/"):
            raise EcorepsError("Bildadresse außerhalb von ecoreps")
        return self._get(url).body()

    def pdf(self, html_file: Path, footer: str) -> bytes:
        """Druckt eine lokale HTML-Datei (Bilder relativ daneben) als PDF mit Fußzeile."""
        page = self._context.new_page()
        try:
            page.goto(html_file.resolve().as_uri(), wait_until="load")
            return page.pdf(
                format="A4", print_background=True, prefer_css_page_size=True, display_header_footer=True,
                header_template="<span></span>",
                footer_template=(
                    '<div style="font:7.5px -apple-system,Helvetica,Arial,sans-serif;color:#6b7078;width:100%;'
                    'padding:0 13mm;display:flex;justify-content:space-between">'
                    f'<span>{escape(footer)}</span><span><span class="pageNumber"></span> / '
                    '<span class="totalPages"></span></span></div>'
                ),
            )
        finally:
            page.close()


def parse_my_courses(raw) -> list[dict]:
    """Antwort von /v2/profile/courses → [{slug, titel, offen}] nur für Kurse des Kontos (active true)."""
    result = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or item.get("active") is not True:
            continue
        try:
            slug = store._slug(str(item.get("url_slug") or ""))
        except store.StoreError:
            continue
        result.append({"slug": slug, "titel": str(item.get("title") or slug).strip(),
                       "offen": item.get("isPurchased") is True})
    return sorted(result, key=lambda c: c["titel"].lower())
