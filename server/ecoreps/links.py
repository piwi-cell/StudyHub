"""Linkdienst für die Videokarten in den PDFs: http://127.0.0.1:47123/video/<kurs>/<vimeo-id>?k=<schlüssel>.

macOS-Vorschau öffnet aus PDFs nur http(s)-Links (file:, relative Links und eigene Schemata wie studyhub://
lehnt sie ab, Mac-Test 17.12.). Darum verlinkt die Karte auf einen festen Port, auf dem StudyHub lauscht,
solange die App läuft. Was ein Klick öffnet, steht in der Einstellung „videolink“:
- "kursseite": die Kursseite im Browser, Video aufgeklappt (Seite, Bilder und Videos liefert dieser Dienst)
- "studyhub":  Tab „ecoreps“ im StudyHub-Fenster an derselben Stelle
- "video":     nur das Video in QuickTime

Der Dienst hat keinen Sitzungs-Token (die PDFs überdauern jede Sitzung). Stattdessen trägt jeder Link
einen festen Schlüssel aus dem Schlüsselbund; ohne ihn antwortet der Dienst mit 403. So können fremde
Webseiten im Browser nichts auslösen oder abrufen. Er bindet nur an 127.0.0.1.
"""

import secrets
import socket
import threading
from collections.abc import Callable
from html import escape
from urllib.parse import quote

import keyring
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

import app_platform
import core
from ecoreps import site, store, videos

HOST, PORT = "127.0.0.1", 47123
KEY_ACCOUNT = "ecoreps-Linkschluessel"
MODES = ("kursseite", "studyhub", "video")

ShowInApp = Callable[[str, str], bool]  # (Kursordner, Vimeo-ID) -> True, wenn das Fenster es zeigt


_key: list[str] = []  # einmal gelesen bzw. erzeugt; ohne Schlüsselbund (Linux-Prüfung) bleibt er im Prozess


def link_key() -> str:
    """Fester Schlüssel der Videolinks; einmal erzeugt, dann aus dem Schlüsselbund."""
    if not _key:
        key = keyring.get_password(core.KEYCHAIN_SERVICE, KEY_ACCOUNT)
        if not key:
            key = secrets.token_urlsafe(16)
            keyring.set_password(core.KEYCHAIN_SERVICE, KEY_ACCOUNT, key)
        _key.append(key)
    return _key[0]


def video_link(slug: str, vimeo_id: str) -> str:
    return f"http://{HOST}:{PORT}/video/{store._slug(slug)}/{vimeo_id}?k={link_key()}"


def _done_page(text: str) -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><html lang="de"><meta charset="utf-8"><title>StudyHub</title>'
        '<style>body{font:15px -apple-system,Helvetica,sans-serif;color:#555;display:grid;place-items:center;'
        'height:90vh}@media(prefers-color-scheme:dark){body{background:#1c1d20;color:#aaa}}</style>'
        f"<p>{escape(text)}</p><script>setTimeout(()=>window.close(),300)</script></html>")


def create_app(show_in_app: ShowInApp | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def check(k: str) -> str:
        if not secrets.compare_digest(k, link_key()):
            raise HTTPException(403, "Ungültiger Link")
        return k

    def course_folder(slug: str) -> str:
        folder = store.course_folders().get(slug)
        if not folder:
            raise HTTPException(404, "Kurs nicht gefunden")
        return folder

    @app.get("/video/{slug}/{vimeo_id}")
    def open_video(slug: str, vimeo_id: str, k: str = Query("")):
        key = check(k)
        folder = course_folder(slug)
        try:
            path = videos.video_path(videos.video_url(slug, vimeo_id))
        except store.StoreError as error:
            core.log(f"ecoreps: Videolink {slug}/{vimeo_id}: {error}")
            raise HTTPException(404, str(error)) from None
        mode = store.load_settings().get("videolink", "kursseite")
        if mode == "video":
            app_platform.play_video(path)
            return _done_page("Video geöffnet. Dieser Tab kann zu.")
        if mode == "studyhub" and show_in_app and show_in_app(folder, vimeo_id):
            return _done_page("In StudyHub geöffnet. Dieser Tab kann zu.")
        return RedirectResponse(f"/kurs/{quote(slug)}?k={quote(key)}#v-{vimeo_id}", status_code=302)

    @app.get("/kurs/{slug}", response_class=HTMLResponse)
    def course_page(slug: str, k: str = Query("")) -> str:
        key = check(k)
        course_folder(slug)
        suffix = f"?k={quote(key)}"
        try:
            return site.page_html(
                slug, lambda p: f"/medien/{quote(slug)}/bild/{quote(p.name)}{suffix}",
                lambda v: f"/medien/{quote(slug)}/video/{v}{suffix}" if site.local_video(slug, v) else None,
                progress_src=f"/kurs/{quote(slug)}/stand{suffix}")
        except store.StoreError as error:
            raise HTTPException(404, str(error)) from None

    @app.post("/kurs/{slug}/stand")
    def save_progress(slug: str, art: str, id: str, an: bool, k: str = Query("")) -> dict:
        check(k)
        course_folder(slug)
        try:
            return store.set_progress(slug, art, id, an)
        except store.StoreError as error:
            raise HTTPException(400, str(error)) from None

    @app.get("/medien/{slug}/bild/{name}")
    def image(slug: str, name: str, k: str = Query("")) -> FileResponse:
        check(k)
        try:
            return FileResponse(site.image_by_name(slug, name))
        except store.StoreError as error:
            raise HTTPException(404, str(error)) from None

    @app.get("/medien/{slug}/video/{vimeo_id}")
    def video(slug: str, vimeo_id: str, k: str = Query("")) -> FileResponse:
        check(k)
        path = site.local_video(slug, vimeo_id)
        if not path:
            raise HTTPException(404, "Video nicht geladen")
        return FileResponse(path, media_type="video/mp4")  # Starlette beantwortet Range-Anfragen (Spulen)

    return app


def start(show_in_app: ShowInApp | None = None):
    """Startet den Dienst im Hintergrund. Ist der Port belegt (zweite Instanz, anderes Programm), bleibt er
    aus; die Videokarten öffnen dann nichts (Fehlerbild F30)."""
    import uvicorn

    try:
        with socket.socket() as probe:
            probe.bind((HOST, PORT))
    except OSError:
        core.log(f"ecoreps: Linkdienst nicht gestartet, Port {PORT} ist belegt")
        return None
    server = uvicorn.Server(uvicorn.Config(create_app(show_in_app), host=HOST, port=PORT, log_level="warning"))
    threading.Thread(target=server.run, daemon=True, name="ecoreps-links").start()
    return server
