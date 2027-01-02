"""Lokale API der Mac-App. Sie ruft nur Funktionen des bestehenden ILIAS-Sync-Kerns auf.

Erreichbar nur über 127.0.0.1 und nur mit dem Sitzungs-Token, den die App beim Start
erzeugt: Andere Webseiten im Browser können die API so nicht ansprechen.
"""

import os
import re
import sys
import threading
import tomllib
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "server"))
os.environ.setdefault("ILIAS_SYNC_APP", "1")
os.environ.setdefault("ILIAS_SYNC_PYTHON", sys.executable)


import keyring  # noqa: E402
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile  # noqa: E402
from fastapi.responses import FileResponse, RedirectResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import ai  # noqa: E402
import app_platform  # noqa: E402
import app_updates  # noqa: E402
import claude_cli  # noqa: E402
import cli  # noqa: E402
import core  # noqa: E402
import courses  # noqa: E402
import deps  # noqa: E402
import ecoreps.fetch  # noqa: E402
import ecoreps.jobs  # noqa: E402
import ecoreps.store  # noqa: E402
import events  # noqa: E402
import features  # noqa: E402
import goodnotes  # noqa: E402
import ilias_vpn  # noqa: E402
import integrations  # noqa: E402
import ki_kontext  # noqa: E402
import lernkontext  # noqa: E402
import lernplan  # noqa: E402
import library  # noqa: E402
import markdown_docs  # noqa: E402
import ordnung  # noqa: E402
import projektpaket  # noqa: E402
import schedule  # noqa: E402
import search_index  # noqa: E402
import studyhub  # noqa: E402
import sync  # noqa: E402
import telegram_bot  # noqa: E402
import uni_vpn  # noqa: E402
import uploads  # noqa: E402
from core import APP_DIR, KEYCHAIN_SERVICE, MIRROR_DIR  # noqa: E402
from deps import (  # noqa: E402  (für Bausteine ausgelagert, hier unter den alten Namen)
    DEMO,
    TOKEN,
    ai_provider,
    api,
    cached_by_path,
    mirror_files,
    mirror_path,
    provider_model,
)

UI_DIR = ROOT / "ui"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]

def build_id(root: Path) -> str:
    """Kennung des ausgelieferten Programmcodes, auch in Installationen ohne Git."""
    paths = [root / name for name in ("main.py", "menubar.py", "pyproject.toml", "uv.lock")]
    for folder in ("core", "server", "ui/studyhub"):
        paths.extend(path for path in (root / folder).rglob("*")
                     if path.suffix in {".py", ".js", ".css", ".html"})
    digest = sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()[:12]


BUILD_ID = build_id(ROOT)

APP_DIR.mkdir(parents=True, exist_ok=True)
_sync_thread: threading.Thread | None = None
_sync_error: str | None = None
_index_wake = threading.Event()  # weckt die Aufnahme neuer Dateien in die Suche (z. B. nach einem Abgleich)
_stopping = threading.Event()
INDEX_INTERVAL = 600  # Sekunden zwischen zwei Durchläufen der Suchaufnahme
EVENT_INTERVAL = 5  # Sekunden zwischen zwei Blicken in die Ereignis-Warteschlange
FILE_EVENTS = {"datei.neu", "datei.geaendert", "datei.entfernt"}


def search_index_worker() -> None:
    """Nimmt neue oder geänderte Kursdateien im Hintergrund in die Volltextsuche auf."""
    _index_wake.wait(5)  # App erst in Ruhe starten lassen
    while not _stopping.is_set():
        _index_wake.clear()
        try:
            if not sync_running():
                library.scan()  # Verzeichnis der Kursbibliothek (erster Start: ganzer Bestand)
                files = [(p, core.nfc(p.relative_to(MIRROR_DIR).as_posix())) for p in mirror_files()]
                if added := search_index.index_all(files, stop=_stopping.is_set):
                    core.log(f"Suche: {added} Dateien durchsuchbar gemacht")
                made = markdown_docs.ensure_all(files, stop=_stopping.is_set)  # Textfassung für die KI
                if made:
                    core.log(f"Markdown: {made} Dokumente als Markdown abgelegt")
                if added or made:  # neue oder geänderte Dateien: vorhandene Projektpakete auffrischen
                    projektpaket.refresh_existing(core.load_config())
                events.ack("suche", events.fetch("suche", FILE_EVENTS)[1])  # eigene Änderungen sind erledigt
        except Exception as error:  # der Hintergrund-Thread darf die App nie mitreißen
            core.log(f"Suche: Aufnahme fehlgeschlagen ({error})")
        _index_wake.wait(INDEX_INTERVAL)


def event_worker() -> None:
    """Stellt Ereignisse zu (core/events.py): an aktive Bausteine und an die Suchaufnahme, die bei neuen oder
    geänderten Dateien sofort statt erst nach INDEX_INTERVAL läuft. So kommt auch an, was der
    Hintergrund-Abgleich gemeldet hat, während die App zu war."""
    last_error = ""
    try:
        if removed := events.prune():
            core.log(f"Ereignisse: {removed} alte gelöscht")
    except Exception as error:
        core.log(f"Ereignisse: Aufräumen fehlgeschlagen ({error})")
    while not _stopping.wait(EVENT_INTERVAL):
        try:
            features.deliver_events()
            if events.fetch("suche", FILE_EVENTS)[0]:
                _index_wake.set()  # die Suchaufnahme bestätigt nach ihrem Durchlauf
            last_error = ""
        except Exception as error:  # der Hintergrund-Thread darf die App nie mitreißen
            if str(error) != last_error:  # nicht alle 5 s dieselbe Zeile
                core.log(f"Ereignisse: Zustellung fehlgeschlagen ({error})")
            last_error = str(error)


def vpn_retry_worker():
    while not _stopping.wait(120):
        try:
            if core.load_state().get("vpn_pending") and not sync_running():
                sync.run(retry_vpn=True)
                _index_wake.set()
        except Exception as error:
            core.log(f"ILIAS-Wiederanlauf: {type(error).__name__}")


def schedule_refresh() -> None:
    """Abgleich-Job der App auf diese Installation umstellen (nach einem Update oder Umzug)."""
    try:
        if schedule.refresh(core.load_config()["interval_minutes"]):
            core.log(f"Abgleich: Hintergrund-Job nutzt jetzt {ROOT}")
    except Exception as error:  # der Hintergrund-Thread darf die App nie mitreißen
        core.log(f"Abgleich: Hintergrund-Job nicht aktualisiert ({error})")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _stopping.clear()
    threading.Thread(target=search_index_worker, daemon=True, name="suchindex").start()
    threading.Thread(target=event_worker, daemon=True, name="ereignisse").start()
    if not DEMO:  # Demo-Modus und Tests rufen die Seite der UB und Telegram nie ab
        threading.Thread(target=vpn_retry_worker, daemon=True, name="vpn-retry").start()
        threading.Thread(target=schedule_refresh, daemon=True, name="abgleich-job").start()
        commands = features.telegram_commands()  # z. B. /bib aus dem Baustein Bibliotheken
        threading.Thread(target=integrations.run_telegram_bot, args=(_stopping, commands),
                         daemon=True, name="telegram-bot").start()
    features.start_all()
    yield
    features.stop_all()
    _stopping.set()
    _index_wake.set()


app = FastAPI(title="StudyHub", lifespan=lifespan)
features.mount(app)  # Bausteine (server/features/): Router immer eingehängt, ausgeschaltet 404


# --- Hilfen -------------------------------------------------------------------


@app.post("/api/app-update/{kind}", dependencies=[api])
def app_update(kind: str, build: str = "") -> dict:
    if DEMO or not app_updates.installed():
        return {"enabled": False}
    app_updates.busy = lambda: sync_running() or ecoreps.jobs.running()
    return app_updates.action(kind, build)


def sync_running() -> bool:
    if _sync_thread and _sync_thread.is_alive():
        return True
    if not sync.LOCK_FILE.exists():
        return False
    return app_platform.is_locked(sync.LOCK_FILE)  # läuft ein Abgleich aus dem Hintergrund-Job?




def file_infos(paths: list[Path], cached: dict[str, dict]) -> list[dict]:
    """file_info für alle Dateien; Dateien, die seit dem Auflisten verschwunden sind, fallen weg."""
    infos = []
    for path in paths:
        try:
            infos.append(file_info(path, cached))
        except FileNotFoundError:
            continue
    return infos


def file_info(path: Path, cached: dict[str, dict]) -> dict:
    relative = core.nfc(path.relative_to(MIRROR_DIR).as_posix())
    stat = path.stat()
    entry = cached.get(relative, {})
    return {
        "path": relative,
        "name": path.name,
        "course": relative.split("/", 1)[0],
        "folder": "/".join(relative.split("/")[1:-1]),
        "ext": path.suffix.lower().lstrip("."),
        "size": stat.st_size,
        "mtime": stat.st_mtime,
        "ai": {"summary": bool(entry.get("summary")), "flashcards": bool(entry.get("flashcards")),
               "qa": len(entry.get("qa", []))},
    }





def log_tail(lines: int = 60) -> list[str]:
    if not core.LOG_FILE.exists():
        return []
    return core.LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]


# --- Seiten -------------------------------------------------------------------


@app.get("/")
def index(request: Request) -> RedirectResponse:
    """Die Oberfläche ist StudyHub (die frühere klassische Ansicht gibt es nicht mehr)."""
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(f"/ui/studyhub/index.html{query}")


class UIFiles(StaticFiles):
    """Oberfläche immer beim Server nachfragen (ETag): Ohne Angabe cachen Browser Skripte heuristisch und
    zeigen nach einem Update sonst die alte Fassung."""

    async def get_response(self, path: str, scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/ui", UIFiles(directory=UI_DIR), name="ui")


# --- Status -------------------------------------------------------------------


@app.get("/api/status", dependencies=[api])
def status() -> dict:
    config, state = core.load_config(), core.load_state()
    files = mirror_files()
    cached = cached_by_path()
    recent = sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)[:8]
    running = sync_running()
    return {
        "demo": DEMO,
        "configured": bool(config["uni_id"] and config["target_dir"]),
        "uni_id": config["uni_id"],
        "target_dir": config["target_dir"],
        "interval": config["interval_minutes"],
        "schedule_active": schedule.is_active() if not DEMO else False,
        "platform": {"name": app_platform.NAME, **app_platform.capabilities().as_dict()},
        "features": features.active_ids(),  # eingeschaltete Bausteine (UI blendet die übrigen aus)
        "last_sync": cli.last_sync_line(),
        "running": running,
        "progress": sync.read_progress() if running else None,  # {"text": "3 von 8 Kursen fertig · 1:20", …}
        "sync_error": _sync_error,
        "crawl_failures": state["crawl_failures"],
        "courses_total": len(config["courses"]),
        "courses_synced": sum(1 for s in config["courses"].values() if s["sync"]),
        "files": len(files),
        "ai_results": sum(1 for e in cached.values() for r in ai._results(e)),
        "recent": [file_info(p, cached) for p in recent],
        "modules": {"telegram": config["telegram"], "goodnotes": config["goodnotes"], "notion": bool(config["notion"])},
        "log": log_tail(12),
    }


@app.post("/api/sync", dependencies=[api])
def start_sync() -> dict:
    global _sync_thread, _sync_error
    if sync_running():
        return {"started": False, "message": "Ein Abgleich läuft bereits"}
    if DEMO:
        return {"started": False, "message": "Demo-Modus: kein Abruf von ILIAS"}

    def worker():
        global _sync_error
        _sync_error = None
        try:
            sync.run()
        except Exception as error:  # sync.run fängt selbst fast alles ab
            _sync_error = str(error)
        _index_wake.set()  # neue Dateien gleich durchsuchbar machen

    _sync_thread = threading.Thread(target=worker, daemon=True)
    _sync_thread.start()
    return {"started": True}


@app.get("/api/log", dependencies=[api])
def log() -> dict:
    return {"lines": log_tail(200)}


# --- Kurse --------------------------------------------------------------------


@app.get("/api/courses", dependencies=[api])
def list_courses() -> dict:
    config = core.load_config()
    counts: dict[str, int] = {}
    for path in mirror_files():
        top = path.relative_to(MIRROR_DIR).parts[0]
        counts[top] = counts.get(top, 0) + 1
    items = [{"title": t, **s, "files": counts.get(s["name"].split("/")[0], 0) if not s.get("group") else None}
             for t, s in config["courses"].items()]
    return {"courses": sorted(items, key=lambda c: c["name"].casefold()),
            "include_new": config["include_new_courses"]}


class CourseUpdate(BaseModel):
    title: str
    sync: bool | None = None
    name: str | None = None


@app.patch("/api/courses", dependencies=[api])
def update_course(update: CourseUpdate) -> dict:
    if sync_running():
        raise HTTPException(409, "Gerade läuft ein Abgleich, bitte gleich noch einmal versuchen")
    with core.locked(core.CONFIG_FILE), core.locked(core.STATE_FILE):
        config, state = core.load_config(), core.load_state()
        if update.title not in config["courses"]:
            raise HTTPException(404, "Kurs nicht gefunden")
        if update.sync is not None:
            config["courses"][update.title]["sync"] = update.sync
        old = config["courses"][update.title]["name"]
        if update.name:
            if not cli.rename_course(config, state, update.title, update.name):
                raise HTTPException(409, f"„{courses.safe_folder_name(update.name)}“ ist schon vergeben")
        core.save_config(config)
        core.save_state(state)
    if (new := config["courses"][update.title]["name"]) != old:
        rename_app_data(old, new)
    return {"ok": True}


def rename_app_data(old: str, new: str) -> None:
    """Kursordner umbenannt: KI-Ergebnisse, Lernplan, Karten und Suche hängen am Pfad und ziehen mit."""
    ai.rename_folder(old, new)
    studyhub.rename_folder(old, new)
    search_index.rename_folder(old, new)
    markdown_docs.rename_folder(old, new)
    projektpaket.rename_folder(old, new)
    features.course_renamed(old, new)
    library.rename_folder(old, new)
    core.log(f"Kurs umbenannt: {old} → {new} (Lernstand und KI-Ergebnisse übernommen)")


class IncludeNew(BaseModel):
    include_new: bool


@app.post("/api/courses/include-new", dependencies=[api])
def include_new(body: IncludeNew) -> dict:
    core.update_config(lambda config: config.update(include_new_courses=body.include_new))
    return {"ok": True}


# --- Bausteine (Katalog) --------------------------------------------------------


class FeatureSwitch(BaseModel):
    enabled: bool


class FeaturePack(BaseModel):
    pack: Literal["dateien", "lernen", "alles"]


@app.get("/api/features", dependencies=[api])
def feature_catalog() -> dict:
    return {"features": features.catalog()}


@app.patch("/api/features/{feature_id}", dependencies=[api])
def switch_feature(feature_id: str, body: FeatureSwitch) -> dict:
    try:
        feature = features.get(feature_id)
    except KeyError:
        raise HTTPException(404, "Baustein nicht gefunden") from None
    features.set_enabled(feature, body.enabled, "Einstellungen › Bausteine")
    return {"features": features.catalog()}


class FeatureCourse(BaseModel):
    kurs: str  # Kursordner
    enabled: bool


@app.patch("/api/features/{feature_id}/kurse", dependencies=[api])
def switch_feature_course(feature_id: str, body: FeatureCourse) -> dict:
    """Baustein in einem einzelnen Kurs ein- oder ausblenden."""
    try:
        feature = features.get(feature_id)
    except KeyError:
        raise HTTPException(404, "Baustein nicht gefunden") from None
    known = {c["name"].split("/")[0] for c in core.load_config()["courses"].values()}
    if body.kurs not in known and not (body.kurs and (core.MIRROR_DIR / courses.safe_folder_name(body.kurs)).is_dir()):
        raise HTTPException(404, "Kurs nicht gefunden")
    features.set_course(feature, body.kurs, body.enabled)
    return {"aus": features.off_by_course().get(body.kurs, [])}


@app.post("/api/features/pack", dependencies=[api])
def feature_pack(body: FeaturePack) -> dict:
    features.apply_pack(body.pack)
    return {"features": features.catalog()}


# --- Dateien ------------------------------------------------------------------


@app.get("/api/files", dependencies=[api])
def list_files() -> dict:
    cached = cached_by_path()
    files = file_infos(mirror_files(), cached)
    files.sort(key=lambda f: (f["course"].casefold(), ordnung.natural(f["folder"]), ordnung.natural(f["name"])))
    return {"files": files}


@app.get("/api/file", dependencies=[api])
def get_file(path: str) -> FileResponse:
    file = mirror_path(path)
    return FileResponse(file, content_disposition_type="inline", filename=file.name)


@app.post("/api/reveal", dependencies=[api])
def reveal(body: dict) -> dict:
    root = library.library_dir()
    file = mirror_path(body.get("path", ""))  # nur Dateien aus dem Spiegel, kein „../“
    target = root / file.relative_to(MIRROR_DIR.resolve()) if root else None
    file = target if target and target.exists() else file
    app_platform.reveal(file)
    return {"ok": True}


@app.post("/api/open", dependencies=[api])
def open_file(body: dict) -> dict:
    app_platform.open_path(mirror_path(body.get("path", "")))
    return {"ok": True}


# --- KI -----------------------------------------------------------------------


@app.get("/api/ai/providers", dependencies=[api])
def ai_providers() -> dict:
    config = core.load_config()
    return {**ai.providers(), "default_provider": ai_provider(config),
            "claude_model": config.get("claude_model", ai.DEFAULT_CLAUDE_MODEL),
            "openai_model": config.get("openai_model", ai.DEFAULT_OPENAI_MODEL),
            "gemini_model": config.get("gemini_model", ai.DEFAULT_GEMINI_MODEL),
            "gemma_api_model": ai.gemma_api_model()}


@app.get("/api/ai/claude-status", dependencies=[api])
def ai_claude_status() -> dict:
    """Ist Claude Code installiert und mit dem Claude-Abo angemeldet? (frisch geprüft)"""
    return claude_cli.status(refresh=True)


@app.post("/api/ai/claude-login", dependencies=[api])
def ai_claude_login() -> dict:
    """Öffnet die Anmeldung bei Claude (Terminal mit `claude auth login`, danach im Browser bestätigen)."""
    try:
        claude_cli.open_login()
    except claude_cli.CLIError as error:
        raise HTTPException(400, str(error)) from None
    return {"ok": True}


@app.post("/api/markdown/zeigen", dependencies=[api])
def markdown_reveal() -> dict:
    """Ordner mit den Markdown-Fassungen im Finder öffnen (für Claude oder andere KI-Werkzeuge)."""
    markdown_docs.MD_DIR.mkdir(parents=True, exist_ok=True)
    app_platform.open_path(markdown_docs.MD_DIR)
    return {"ok": True, "pfad": str(markdown_docs.MD_DIR)}


@app.get("/api/ai/usage", dependencies=[api])
def ai_usage(month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$")) -> dict:
    """Geschätzte KI-Kosten eines Monats (gespeicherte Ergebnisse, Listenpreise)."""
    return ai.usage(month)


@app.get("/api/search", dependencies=[api])
def search(q: str = Query("", max_length=200)) -> dict:
    """Suche oben in StudyHub: Dateinamen und Text der Unterlagen (Volltextindex, im Hintergrund aufgebaut)."""
    files = list_files()["files"]
    readable = sum(1 for f in files if "." + f["ext"] in search_index.EXTENSIONS)
    return {"treffer": studyhub.search_hits(q, files, search_index.search_material(q)),
            "ausstehend": max(0, readable - search_index.index_count())}


@app.get("/api/ai/result", dependencies=[api])
def ai_result(path: str) -> dict:
    entry = ai.load_entry(mirror_path(path))
    return {"summary": entry.get("summary"), "flashcards": entry.get("flashcards"), "qa": entry.get("qa", [])}


class AIRequest(BaseModel):
    path: str
    task: str
    provider: str | None = None
    question: str = ""
    force: bool = False


@app.post("/api/ai/run", dependencies=[api])
def ai_run(body: AIRequest) -> dict:
    config = core.load_config()
    provider = body.provider or ai_provider(config)
    model = provider_model(config, provider)
    try:
        return ai.run(mirror_path(body.path), body.path, body.task, provider,
                      model=model, question=body.question, force=body.force)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


class ShareRequest(BaseModel):
    path: str
    task: Literal["summary", "thema", "flashcards", "original"]
    target: Literal["telegram", "remarkable", "goodnotes"]


@app.post("/api/share", dependencies=[api])
def share(body: ShareRequest) -> dict:
    file = mirror_path(body.path)
    try:
        send_pdf = {"remarkable": integrations.send_remarkable, "goodnotes": integrations.send_goodnotes}
        if body.task == "original":
            if body.target not in send_pdf:
                raise HTTPException(400, "Originaldateien gehen nur ans reMarkable oder an GoodNotes")
            if file.suffix.lower() != ".pdf":
                raise HTTPException(400, "Weitergegeben werden nur PDFs")
            return {"ok": True, "via": send_pdf[body.target](file)}
        result = ai.load_entry(file).get(body.task)
        if not result:
            raise HTTPException(400, "Noch kein Ergebnis vorhanden")
        if body.task == "thema":  # Lernthema wie eine Zusammenfassung weitergeben
            result, body.task = {"output": ai.thema_markdown(result["output"])}, "summary"
        if body.target == "telegram":
            if not core.load_config()["telegram"]:
                raise HTTPException(400, "Telegram ist nicht verbunden (Einstellungen › Telegram)")
            integrations.send_telegram(file.stem, body.task, result["output"])
            return {"ok": True, "via": "Telegram"}
        label = "Lernkarten" if body.task == "flashcards" else "Zusammenfassung"
        pdf = integrations.text_to_pdf(integrations.result_as_text(file.stem, body.task, result["output"]),
                                       f"{file.stem} – {label}")
        return {"ok": True, "via": send_pdf[body.target](pdf)}
    except integrations.ShareError as error:
        raise HTTPException(400, str(error)) from None


# --- Einstellungen ------------------------------------------------------------


@app.get("/api/settings", dependencies=[api])
def settings() -> dict:
    config = core.load_config()
    return {
        "uni_id": config["uni_id"],
        "has_password": bool(config["uni_id"] and keyring.get_password(KEYCHAIN_SERVICE, config["uni_id"])),
        "target_dir": config["target_dir"],
        "interval": config["interval_minutes"],
        "schedule_active": schedule.is_active() if not DEMO else False,
        "vpn_client": not DEMO and uni_vpn.available(),
        "vpn_auto": bool(config.get("vpn_auto")),
        "vpn_fehler": config.get("vpn_fehler", ""),
        "has_vpn_password": bool(keyring.get_password(KEYCHAIN_SERVICE, uni_vpn.PASSWORD_ACCOUNT)),
        "telegram": config["telegram"],
        "goodnotes": config["goodnotes"],
        "goodnotes_available": goodnotes.find_app() is not None,
        "theme": config.get("theme", "system"),
        "oberflaeche": config.get("oberflaeche", "fenster"),  # main.py: Fenster oder nur Menüleiste (menubar.py)
        "tour_gesehen": bool(config.get("tour_gesehen")),
        "notion": bool(config["notion"]),
        "ai_provider": ai_provider(config),
        "claude_model": config.get("claude_model", ai.DEFAULT_CLAUDE_MODEL),
        "has_api_key": bool(ai.api_key()),
        "has_profile": ai.has_profile(),
        "openai_model": config.get("openai_model", ai.DEFAULT_OPENAI_MODEL),
        "has_openai_key": bool(ai.openai_key()),
        "gemini_model": config.get("gemini_model", ai.DEFAULT_GEMINI_MODEL),
        "gemma_api_model": ai.gemma_api_model(),
        "has_google_key": bool(ai.google_key()),
        "remarkable": integrations.remarkable_status(),
        "demo": DEMO,
        "data_dir": str(APP_DIR),
        "version": app_updates.state()["version"] if app_updates.installed() else VERSION,
        "build_id": BUILD_ID,
        "code_dir": str(ROOT),
        "folder_suggestions": folder_suggestions(),
    }


def folder_suggestions() -> list[dict]:
    """Zielordner-Vorschläge für den Einrichtungs-Assistenten, wie im Terminal-Assistenten."""
    suggestions = [{"label": "StudyHub im Benutzerordner", "path": str(library.DEFAULT_DIR),
                    "hint": "Standard, nur auf diesem Mac"}]
    if cli.ICLOUD.exists():
        suggestions.append({"label": "iCloud Drive › ILIAS", "path": str(cli.ICLOUD / "ILIAS"),
                            "hint": "auch auf iPad und iPhone, gut für GoodNotes"})
    suggestions.append({"label": "Dokumente › ILIAS", "path": str(Path.home() / "Documents/ILIAS"),
                        "hint": "nur auf diesem Mac"})
    return suggestions


class Account(BaseModel):
    uni_id: str
    password: str


@app.post("/api/account", dependencies=[api])
def account(body: Account) -> dict:
    """Speichert die Zugangsdaten und prüft sie bei ILIAS (wie „ilias-sync zugang“ der Terminal-Version)."""
    config = core.load_config()
    uni_id = body.uni_id.strip()
    if not uni_id or not body.password:
        raise HTTPException(400, "Uni-ID und Passwort angeben")
    if ilias_vpn.probe() == "vpn":
        raise HTTPException(503, ilias_vpn.MESSAGE)
    previous = config["uni_id"]
    config["uni_id"] = uni_id  # für die PFERD-Konfiguration; gespeichert wird unten in die frische Fassung
    keyring.set_password(KEYCHAIN_SERVICE, uni_id, body.password)
    (APP_DIR / "cookies.txt").unlink(missing_ok=True)
    try:
        result = sync.run_pferd(config, list_only=True)
    except sync.CrawlFailed as failure:
        cli._forget_password(uni_id)
        raise HTTPException(400, "Anmeldung fehlgeschlagen. Uni-ID oder Passwort falsch?" if failure.login
                            else "Keine Verbindung zu ILIAS. Internet prüfen.") from None
    if previous and previous != uni_id:
        cli._forget_password(previous)

    def remember(fresh: dict) -> None:  # die Prüfung dauert: Einstellungen von währenddessen nicht überschreiben
        fresh["uni_id"] = uni_id
        fresh["courses"].update({key: c for key, c in result["new"].items() if key not in fresh["courses"]})

    core.update_config(remember)
    return {"ok": True, "courses": len(result["entries"])}


class SettingsUpdate(BaseModel):
    target_dir: str | None = None
    interval: int | None = None
    schedule_active: bool | None = None
    goodnotes: bool | None = None
    vpn_auto: bool | None = None
    vpn_password: Annotated[str, Field(max_length=300)] | None = None  # leer: wieder das ILIAS-Passwort
    theme: Literal["system", "hell", "dunkel"] | None = None
    oberflaeche: Literal["fenster", "menueleiste"] | None = None
    tour_gesehen: bool | None = None
    zugeklappt: list[Annotated[str, Field(max_length=300)]] | None = Field(None, max_length=1000)
    ai_provider: str | None = None
    claude_model: str | None = None
    api_key: str | None = None
    openai_model: str | None = None
    openai_key: str | None = None
    gemini_model: str | None = None
    gemma_api_model: str | None = None
    google_key: str | None = None


@app.patch("/api/settings", dependencies=[api])
def update_settings(body: SettingsUpdate) -> dict:
    # Gesperrt, damit ein gleichzeitiger Abgleich (update_config) keine Änderung überschreibt oder verliert
    with core.locked(core.CONFIG_FILE), core.locked(core.STATE_FILE):
        config, state = core.load_config(), None  # state nur laden, wenn der Zielordner wechselt
        if body.target_dir is not None:
            target = Path(body.target_dir.strip()).expanduser()
            if not body.target_dir.strip() or not target.is_absolute():
                raise HTTPException(400, "Bitte einen vollständigen Ordnerpfad angeben, z. B. ~/Documents/ILIAS")
            if str(target) != config["target_dir"] and sync_running():
                raise HTTPException(409, "Gerade läuft ein Abgleich, bitte danach den Zielordner ändern")
            try:
                target.mkdir(parents=True, exist_ok=True)
            except OSError as error:
                raise HTTPException(400, f"Ordner lässt sich nicht anlegen ({error.strerror})") from None
            if str(target) != config["target_dir"]:
                config["target_dir"] = str(target)
                state = core.load_state()
                state["published"] = {}  # in den neuen Ordner alles einmal kopieren
        if body.interval in (30, 60):
            config["interval_minutes"] = body.interval
        if body.goodnotes is not None:
            config["goodnotes"] = body.goodnotes and goodnotes.find_app() is not None
        if body.vpn_auto is not None:
            if body.vpn_auto and (DEMO or not uni_vpn.available()):
                raise HTTPException(400, "Dafür muss der Cisco Secure Client installiert sein")
            config["vpn_auto"], config["vpn_fehler"] = body.vpn_auto, ""
            uni_vpn.ATTEMPT_FILE.unlink(missing_ok=True)
        if body.vpn_password is not None:
            if body.vpn_password:
                keyring.set_password(KEYCHAIN_SERVICE, uni_vpn.PASSWORD_ACCOUNT, body.vpn_password)
            else:
                cli._forget_password(uni_vpn.PASSWORD_ACCOUNT)
            config["vpn_fehler"] = ""
        if body.theme is not None:
            config["theme"] = body.theme
        if body.oberflaeche is not None:
            config["oberflaeche"] = body.oberflaeche
        if body.tour_gesehen is not None:
            config["tour_gesehen"] = body.tour_gesehen
        if body.zugeklappt is not None:  # Tab „Dokumente“: eingeklappte Gruppen und Lernplan-Karten
            config["zugeklappt"] = sorted(set(body.zugeklappt))
        if body.ai_provider in ai.PROVIDERS:
            config["ai_provider"], config["abo_standard"] = body.ai_provider, True
        if body.claude_model in ai.CLAUDE_MODELS:
            config["claude_model"] = body.claude_model
        if body.api_key is not None:
            ai.set_api_key(body.api_key)
        if body.openai_model in ai.OPENAI_MODELS:
            config["openai_model"] = body.openai_model
        if body.openai_key is not None:
            ai.set_openai_key(body.openai_key)
        if body.gemini_model in ai.GEMINI_MODELS:
            config["gemini_model"] = body.gemini_model
        if body.gemma_api_model in ai.GEMMA_API_MODELS:
            config["gemma_api_model"] = body.gemma_api_model
        if body.google_key is not None:
            ai.set_google_key(body.google_key)
        core.save_config(config)
        if state is not None:
            core.save_state(state)
    if body.schedule_active is not None or (body.interval and schedule.is_active()):
        if DEMO:
            raise HTTPException(400, "Im Demo-Modus gibt es keinen Zeitplan")
        if body.schedule_active is False:
            schedule.stop()
        elif config["uni_id"] and config["target_dir"]:
            schedule.start(config["interval_minutes"])
        else:
            raise HTTPException(400, "Erst Uni-Zugang und Zielordner einrichten")
    return settings()


@app.post("/api/vpn/connect", dependencies=[api])
def vpn_connect() -> dict:
    """Uni-VPN jetzt verbinden (Knopf auf der Startseite und in den Einstellungen)."""
    if DEMO:
        raise HTTPException(400, "Im Demo-Modus nicht verfügbar")
    try:
        uni_vpn.connect(core.load_config())
    except uni_vpn.VPNError as error:
        uni_vpn.remember_result(error)
        raise HTTPException(503, str(error)) from None
    uni_vpn.remember_result(None)
    return {"ok": True, "pausiert": bool(core.load_state().get("vpn_pending"))}


@app.get("/api/vpn/status", dependencies=[api])
def vpn_status() -> dict:
    """Steht der Uni-VPN? Eigene Abfrage, weil „vpn state“ dauern kann und /api/studyhub nicht bremsen soll."""
    return {"verbunden": not DEMO and uni_vpn.connected()}


class TelegramConnect(BaseModel):
    token: str
    chat: str = ""  # leer: die App erkennt den Chat an der ersten Nachricht an den Bot


@app.post("/api/telegram/connect", dependencies=[api])
def telegram_connect(body: TelegramConnect) -> dict:
    """Prüft den Bot-Token. Ohne Chat-ID wartet sie bis zu 5 Minuten auf eine Nachricht an den Bot;
    mit Chat-ID prüft sie diese mit der Begrüßungsnachricht."""
    token, chat_id = body.token.strip(), body.chat.strip()
    if not re.fullmatch(r"\d+:[\w-]+", token):
        raise HTTPException(400, "Das sieht nicht wie ein Bot-Token aus (Form: 123456789:ABC…)")
    if chat_id and not re.fullmatch(r"-?\d+", chat_id):
        raise HTTPException(400, "Die Chat-ID besteht nur aus Ziffern")
    welcome = ("✅ <b>StudyHub ist mit Telegram verbunden.</b>\nHier kommen neue Dateien, Zusammenfassungen, "
               "Lernkarten und Bibliotheks-Meldungen an.\n\n/bib zeigt, wie voll die Bibliotheken gerade sind.")
    try:
        bot = telegram_bot._call(token, "getMe")
        if chat_id:
            telegram_bot._call(token, "sendMessage", chat_id=chat_id, text=welcome, parse_mode="HTML")
            who = ""
        else:
            app_platform.open_url(f"https://t.me/{bot['username']}")
            chat = telegram_bot._wait_for_private_chat(token)
            chat_id = str(chat["id"])
            who = " ".join(filter(None, [chat.get("first_name"), chat.get("last_name")]))
    except telegram_bot.TelegramError as error:
        raise HTTPException(400, f"Telegram: {error}") from None
    keyring.set_password(KEYCHAIN_SERVICE, "Telegram-Token", token)
    keyring.set_password(KEYCHAIN_SERVICE, "Telegram-Chat", chat_id)
    core.update_config(lambda config: config.update(telegram=True, telegram_bot=bot["username"]))
    if who:
        try:
            telegram_bot.send(welcome)
        except telegram_bot.TelegramError as error:
            core.log(f"Telegram: Begrüßung nicht gesendet ({error})")
    return {"ok": True, "bot": bot["username"], "who": who}


@app.post("/api/telegram/disconnect", dependencies=[api])
def telegram_disconnect() -> dict:
    telegram_bot.remove()
    core.update_config(lambda config: config.update(telegram=False, telegram_bot=""))
    return {"ok": True}


@app.post("/api/telegram/test", dependencies=[api])
def telegram_test() -> dict:
    try:
        telegram_bot.send("👋 Testnachricht von StudyHub.")
    except telegram_bot.TelegramError as error:
        raise HTTPException(400, f"Telegram: {error}") from None
    return {"ok": True}


# --- StudyHub (neue Oberfläche) -------------------------------------------------


@app.get("/api/studyhub", dependencies=[api])
def studyhub_data() -> dict:
    """Alle Daten für ui/studyhub im Format von DATEN und MODUL_DETAILS (siehe docs/studyhub-api.md)."""
    config, cached = core.load_config(), cached_by_path()
    files = file_infos(mirror_files(), cached)
    status = core.load_state()
    data = studyhub.overview(config, files, cached, studyhub.load_state(), exams=studyhub.load_exams(),
                             hidden=[file_info(p, cached) for p in mirror_files(True)], contribute=features.overview,
                             rubriken=studyhub.rubriken())
    # feste Anker (VL03, Ü04 …) wie im Projektpaket und in den MCP-Werkzeugen get_slide/get_task
    files_by_module = [f for detail in data["details"].values() for g in detail["dokumente"] for f in g["dateien"]]
    anchors = projektpaket.anchors_for([f["pfad"] for f in files_by_module])
    for f in files_by_module:
        f["anker"] = anchors.get(f["pfad"])
    data["sync"] = {
        "configured": bool(config["uni_id"] and config["target_dir"]), "demo": DEMO, "running": sync_running(),
        "vpn": not DEMO and bool(status.get("vpn_pending")),
        "vpn_zeitraum": not DEMO and ilias_vpn.holiday(),
        "vpn_client": not DEMO and uni_vpn.available(),
        "vpn_auto": bool(config.get("vpn_auto")),
        "letzter": cli.last_sync_line(), "fehler": status["crawl_failures"],
    }
    data["features"] = features.active_ids()  # eingeschaltete Bausteine; die UI blendet die übrigen aus
    data["theme"] = config.get("theme", "system")  # Hell/Dunkel (Einstellungen › Darstellung)
    data["tour_gesehen"] = bool(config.get("tour_gesehen"))  # geführte Tour einmal nach der Einrichtung
    data["zugeklappt"] = config.get("zugeklappt", [])  # eingeklappte Gruppen im Tab „Dokumente“ (app.js)
    data["rubriken"] = list(ordnung.ARTEN)  # Ziele für „Verschieben nach“ (Mehrfachauswahl im Tab „Dokumente“)
    data["kategorien"] = list(uploads.CATEGORIES)  # Ziele für „Neu einsortieren“ im Tab „Dokumente“
    off = features.off_by_course()
    for detail in data["details"].values():
        detail["bausteineAus"] = off.get(detail["kurs"], [])  # in diesem Kurs ausgeblendet
    return data


class PackageRequest(BaseModel):
    kurs: str


@app.post("/api/projektpaket", dependencies=[api])
def project_package(body: PackageRequest) -> dict:
    """Projektpaket eines Kurses anlegen oder auffrischen (<Zielordner>/<Kurs>/Projektpaket)."""
    try:
        return projektpaket.build(_course(body.kurs), core.load_config())
    except (projektpaket.PackageError, OSError) as error:
        raise HTTPException(400, str(error)) from None


@app.post("/api/projektpaket/zeigen", dependencies=[api])
def project_package_reveal(body: PackageRequest) -> dict:
    """Projektpaket im Finder zeigen (zum Hochladen in ein Claude-Projekt)."""
    try:
        folder = projektpaket.package_dir(core.load_config(), _course(body.kurs))
    except projektpaket.PackageError as error:
        raise HTTPException(400, str(error)) from None
    if not folder.is_dir():
        raise HTTPException(404, "Noch kein Projektpaket: erst erstellen")
    app_platform.open_path(folder)
    return {"ok": True, "pfad": str(folder)}


class LernplanUpdate(BaseModel):
    pfad: str
    status: str | None = None
    notiz: str | None = None


@app.patch("/api/studyhub/lernplan", dependencies=[api])
def studyhub_lernplan(body: LernplanUpdate) -> dict:
    mirror_path(body.pfad)  # nur echte Dateien
    try:
        return studyhub.set_state(body.pfad, body.status, body.notiz)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


class Ausblenden(BaseModel):
    pfad: str
    ausgeblendet: bool = True


@app.patch("/api/studyhub/ausblenden", dependencies=[api])
def studyhub_ausblenden(body: Ausblenden) -> dict:
    """Datei nur in der App aus- oder wieder einblenden. Auf dem Mac und in ILIAS bleibt sie."""
    mirror_path(body.pfad)  # nur echte Dateien im Spiegel
    studyhub.set_hidden(body.pfad, body.ausgeblendet)
    core.log(f"StudyHub: {body.pfad} {'ausgeblendet' if body.ausgeblendet else 'wieder eingeblendet'}")
    return {"ok": True, "ausgeblendet": body.ausgeblendet}


class Einsortieren(BaseModel):
    pfad: str
    kategorie: str


@app.patch("/api/studyhub/kategorie", dependencies=[api])
def studyhub_kategorie(body: Einsortieren) -> dict:
    """Eigene Datei in eine andere Kategorie unter „Eigene Dateien“ verschieben (Korrektur der KI-Sortierung)."""
    mirror_path(body.pfad)
    config = core.load_config()
    try:
        neu = uploads.recategorize(config, body.pfad, body.kategorie)
    except uploads.UploadError as error:
        raise HTTPException(400, str(error)) from None
    if neu != core.nfc(body.pfad):
        studyhub.move_file(body.pfad, neu)
        _after_upload(config)
    return {"ok": True, "pfad": neu}


class RubrikWahl(BaseModel):
    pfade: list[str] = Field(min_length=1, max_length=1000)
    rubrik: str | None = None  # leer = automatische Zuordnung wiederherstellen


@app.patch("/api/studyhub/rubrik", dependencies=[api])
def studyhub_rubrik(body: RubrikWahl) -> dict:
    """Art (Vorlesung, Übung, …) für mehrere Dateien auf einmal wählen. Gilt nur in der Anzeige: Dateien bleiben
    liegen (ILIAS-Dateien lassen sich ohnehin nicht verschieben), die Wahl bleibt auch nach dem Abgleich."""
    for pfad in body.pfade:
        mirror_path(pfad)
    try:
        count = studyhub.set_rubrik(body.pfade, body.rubrik)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    return {"ok": True, "anzahl": count}


class KlausurUpdate(BaseModel):
    kurs: str
    datum: str | None = None  # YYYY-MM-DD, leer = löschen


@app.patch("/api/studyhub/klausur", dependencies=[api])
def studyhub_klausur(body: KlausurUpdate) -> dict:
    try:
        studyhub.set_exam(_course(body.kurs), body.datum)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    return {"ok": True}


class LernplanSettings(BaseModel):
    kurs: str
    vorlauf: int | None = None  # Tage; leer = Strategie oder Startwert
    angaben: list[dict] = Field(default_factory=list, max_length=lernplan.MAX_ANGABEN)


class LernplanStrategy(BaseModel):
    kurs: str
    pfad: str


class LernkontextPerson(BaseModel):
    kurs: str = ""
    felder: dict[Literal["studiengang", "erklaerung", "sprache", "vorwissen"],
                 Annotated[str, Field(max_length=lernkontext.MAX_FIELD)]]
    notizen: str = Field(default="", max_length=5000)
    kursnotizen: str = Field(default="", max_length=5000)


class LernkontextSwitch(BaseModel):
    an: bool


@app.get("/api/lernkontext", dependencies=[api])
def lernkontext_get(kurs: str = "") -> dict:
    """„Was die KI über dich weiß“: Angaben, Schalter und der Text, der zu einem Kurs wirklich mitgeht."""
    course = _course(kurs) if kurs else ""
    return lernkontext.view(course)


@app.put("/api/lernkontext", dependencies=[api])
def lernkontext_put(body: LernkontextPerson) -> dict:
    course = _course(body.kurs) if body.kurs else ""
    try:
        lernkontext.save_person(body.felder, body.notizen, course, body.kursnotizen)
    except ki_kontext.ProfileError as error:
        raise HTTPException(400, str(error)) from None
    return lernkontext.view(course)


@app.patch("/api/lernkontext", dependencies=[api])
def lernkontext_switch(body: LernkontextSwitch) -> dict:
    """Lernstand und Angaben mitschicken oder nicht (die Arbeitsregeln bleiben)."""
    lernkontext.set_enabled(body.an)
    return {"an": lernkontext.enabled()}


@app.delete("/api/lernkontext", dependencies=[api])
def lernkontext_delete() -> dict:
    """Alle Angaben samt Sicherungen löschen; der Lernstand bleibt (er steht unter „Meine Fehler“)."""
    ki_kontext.clear_profile()
    return lernkontext.view("")


@app.get("/api/lernplan", dependencies=[api])
def lernplan_get(kurs: str) -> dict:
    """Lernplan eines Kurses rückwärts vom Klausurtermin (Strategie, Schritte, Belege)."""
    return lernplan.plan(_course(kurs), active=features.active_ids())


@app.put("/api/lernplan", dependencies=[api])
def lernplan_put(body: LernplanSettings) -> dict:
    """Vorlauf und eigene Angaben zur Klausur (mit Status) speichern."""
    try:
        lernplan.settings(_course(body.kurs), body.vorlauf, body.angaben)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    return lernplan.plan(body.kurs, active=features.active_ids())


@app.post("/api/lernplan/strategie", dependencies=[api])
def lernplan_strategy(body: LernplanStrategy) -> dict:
    """Aus einer Lernstrategie-Datei (Kurs oder „Allgemein“) die Schritte des Plans ableiten."""
    config = core.load_config()
    provider = ai_provider(config)
    try:
        lernplan.strategy_from_file(_course(body.kurs), body.pfad, provider, provider_model(config, provider),
                                    features.active_ids())
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None
    return lernplan.plan(body.kurs, active=features.active_ids())


@app.delete("/api/lernplan/strategie", dependencies=[api])
def lernplan_strategy_remove(kurs: str, alle: bool = False) -> dict:
    """Abgeleitete Strategie entfernen (zurück zu „alle Kurse“ bzw. zum Startwert)."""
    lernplan.clear_strategy(lernplan.GLOBAL if alle else _course(kurs))
    return lernplan.plan(_course(kurs), active=features.active_ids())


_course = deps.require_course


class StudyHubBrowser(BaseModel):
    hash: str = ""


@app.post("/api/studyhub/open-browser", dependencies=[api])
def studyhub_open_browser(request: Request, body: StudyHubBrowser) -> dict:
    """StudyHub an derselben Stelle im Standardbrowser öffnen."""
    # Nur StudyHub-Adressen wie „#/modul/statistik-i/dokumente“ übernehmen, sonst die Startseite
    erlaubt = body.hash.startswith("#/") and all(c.isalnum() or c in "-_/" for c in body.hash[2:])
    ziel = body.hash if erlaubt else ""
    url = f"{str(request.base_url).rstrip('/')}/ui/studyhub/index.html?t={TOKEN}{ziel}"
    app_platform.open_url(url)
    return {"ok": True}


# --- Eigene Dateien hochladen -------------------------------------------------


@app.post("/api/upload", dependencies=[api])
def upload(course: Annotated[str, Form()], files: Annotated[list[UploadFile], File()],
           art: Annotated[Literal["material", "zusammenfassung"], Form()] = "material") -> dict:
    """Dateien in einen Kurs hochladen: Material nach <Kurs>/Eigene Dateien/, eigene Zusammenfassungen
    nach <Kurs>/Eigene Zusammenfassungen/ (siehe server/uploads.py)."""
    # blockweise speichern, save() bricht über 100 MB ab
    return _save_uploads(course, art, [(f.filename or "", iter(lambda f=f: f.file.read(1 << 20), b"")) for f in files])


class UploadPaths(BaseModel):
    course: str
    paths: list[str]
    art: Literal["material", "zusammenfassung"] = "material"


@app.post("/api/upload/paths", dependencies=[api])
def upload_paths(body: UploadPaths) -> dict:
    """Wie /api/upload, aber mit Dateien, die im nativen Dialog der App gewählt wurden (pywebview):
    WebKit im App-Fenster liefert über <input type="file"> nicht immer Dateien."""
    items, missing = [], []
    for raw in body.paths:
        path = Path(raw).expanduser()
        if path.is_file():
            items.append((path.name, path))
        else:
            missing.append(f"{path.name}: nicht gefunden")

    def chunks(path: Path):
        with open(path, "rb") as file:
            yield from iter(lambda: file.read(1 << 20), b"")

    return _save_uploads(body.course, body.art, [(name, chunks(path)) for name, path in items], missing)


def _save_uploads(course: str, art: str, items: list, errors: list[str] | None = None) -> dict:
    config = core.load_config()
    folder = uploads.SUMMARY_FOLDER if art == "zusammenfassung" else uploads.FOLDER
    saved, errors = [], list(errors or [])
    for name, chunks in items:
        try:
            saved.append(uploads.save(config, course, name, chunks, folder))
        except uploads.UploadError as error:
            errors.append(str(error))
    if not saved:
        raise HTTPException(400, "; ".join(errors) or "Keine Datei erhalten")
    _after_upload(config)
    return {"saved": saved, "errors": errors}


def _after_upload(config: dict) -> None:
    # Gleich in den Zielordner kopieren, wenn kein Abgleich läuft (sonst übernimmt das der nächste)
    if not sync_running():
        core.update_state(lambda state: sync.publish(config, state))
    _index_wake.set()


class TreeImport(BaseModel):
    course: str
    path: str


@app.post("/api/import/takeout", dependencies=[api])
def import_takeout(body: TreeImport) -> dict:
    """Eigenen Download (Ordner oder ZIP, im nativen Dialog gewählt) mit Gliederung in einen Kurs übernehmen
    (Einstellungen › Eigene Downloads importieren, siehe uploads.import_tree)."""
    config = core.load_config()
    try:
        result = uploads.import_tree(config, body.course, Path(body.path))
    except uploads.UploadError as error:
        raise HTTPException(400, str(error)) from None
    if result["dokumente"]:
        _after_upload(config)
    return result


class SummaryText(BaseModel):
    kurs: str
    titel: str
    text: str


@app.post("/api/summaries", dependencies=[api])
def summary_write(body: SummaryText) -> dict:
    """In StudyHub geschriebene Zusammenfassung speichern (Markdown unter „Eigene Zusammenfassungen“)."""
    config = core.load_config()
    try:
        path = uploads.save_summary_text(config, body.kurs, body.titel, body.text)
    except uploads.UploadError as error:
        raise HTTPException(400, str(error)) from None
    _after_upload(config)
    return {"ok": True, "pfad": path}


# --- ecoreps als Quelle (server/ecoreps/) ------------------------------------------


@app.get("/api/ecoreps", dependencies=[api])
def ecoreps_status() -> dict:
    """Zugeordnete ecoreps-Kurse, Anmeldestand, laufende Aufgabe und Einstellungen."""
    return {**ecoreps.jobs.status(), "demo": DEMO}


class EcorepsCourse(BaseModel):
    kurs: str  # Kürzel oder Kursadresse https://ecoreps.de/courses/course/<kürzel>
    ordner: str | None = None


def _ecoreps_slug(text: str) -> str:
    try:
        return ecoreps.store.slug_from_input(text)
    except ecoreps.store.StoreError as error:
        raise HTTPException(400, str(error)) from None


@app.post("/api/ecoreps/kurse", dependencies=[api])
def ecoreps_course_add(body: EcorepsCourse) -> dict:
    """ecoreps-Kurs einem Kursordner zuordnen (ILIAS-Kurs oder eigener Ordner nur für ecoreps)."""
    slug = _ecoreps_slug(body.kurs)
    if not (body.ordner or "").strip():
        raise HTTPException(400, "Bitte einen Kursordner angeben")
    try:
        folder = ecoreps.store.set_course_folder(slug, body.ordner)
    except ecoreps.store.StoreError as error:
        raise HTTPException(400, str(error)) from None
    return {"kurs": slug, "ordner": folder}


@app.delete("/api/ecoreps/kurse/{kurs}", dependencies=[api])
def ecoreps_course_remove(kurs: str) -> dict:
    """Zuordnung lösen; abgelegte PDFs bleiben im Kursordner."""
    if ecoreps.jobs.running():
        raise HTTPException(409, "Erst den laufenden ecoreps-Abgleich abwarten")
    ecoreps.store.remove_course(_ecoreps_slug(kurs))
    return {"ok": True}


class EcorepsLogin(BaseModel):
    kurs: str | None = None  # ohne Kurs: erster eingetragener Kurs bzw. ein bekannter Einstieg


@app.post("/api/ecoreps/anmelden", dependencies=[api])
def ecoreps_login(body: EcorepsLogin) -> dict:
    """Öffnet ein Browserfenster für die Anmeldung bei ecoreps (StudyHub sieht kein Passwort).
    Danach holt StudyHub die Kursliste des Kontos (Status-Feld „verfuegbar“)."""
    if DEMO:
        raise HTTPException(400, "Im Demo-Modus nicht verfügbar")
    slug = _ecoreps_slug(body.kurs) if body.kurs else None
    if ecoreps.jobs.login_running():  # zweiter Klick: das offene Fenster zeigen
        return {"ok": True, "fenster": ecoreps.fetch.show_login_window()}
    if not ecoreps.jobs.start_login(slug):
        raise HTTPException(409, "Es läuft bereits eine ecoreps-Aufgabe")
    return {"gestartet": True}


@app.post("/api/ecoreps/abgleich", dependencies=[api])
def ecoreps_sync(body: EcorepsCourse, nur_pdf: bool = False) -> dict:
    """Kurs abgleichen: geänderte Kapitel holen und als PDF unter <Kurs>/ecoreps/ ablegen."""
    if DEMO:
        raise HTTPException(400, "Im Demo-Modus nicht verfügbar")
    slug = _ecoreps_slug(body.kurs)
    if slug not in ecoreps.store.course_folders():
        raise HTTPException(400, "Kurs ist noch keinem Kursordner zugeordnet")
    if not ecoreps.jobs.start_sync(slug, pdf_only=nur_pdf,
                                   on_done=lambda: _after_upload(core.load_config())):
        raise HTTPException(409, "Es läuft bereits eine ecoreps-Aufgabe")
    return {"gestartet": True}


@app.post("/api/ecoreps/abgleich/alle", dependencies=[api])
def ecoreps_sync_all() -> dict:
    """Alle zugeordneten ecoreps-Kurse nacheinander abgleichen."""
    if DEMO:
        raise HTTPException(400, "Im Demo-Modus nicht verfügbar")
    if not ecoreps.store.course_folders():
        raise HTTPException(400, "Noch kein ecoreps-Kurs zugeordnet")
    if not ecoreps.jobs.start_sync_all(on_done=lambda: _after_upload(core.load_config())):
        raise HTTPException(409, "Es läuft bereits eine ecoreps-Aufgabe")
    return {"gestartet": True}


@app.post("/api/ecoreps/kursliste", dependencies=[api])
def ecoreps_course_list() -> dict:
    """Kursliste des ecoreps-Kontos neu holen (braucht eine gültige Anmeldung)."""
    if DEMO:
        raise HTTPException(400, "Im Demo-Modus nicht verfügbar")
    if not ecoreps.jobs.start_course_list():
        raise HTTPException(409, "Es läuft bereits eine ecoreps-Aufgabe")
    return {"gestartet": True}


@app.post("/api/ecoreps/stopp", dependencies=[api])
def ecoreps_stop() -> dict:
    """Laufenden Abgleich nach dem aktuellen Kapitel beenden."""
    ecoreps.jobs.stop()
    return {"ok": True}


class EcorepsPackageExport(BaseModel):
    ziel: str | None = None  # Ordner oder .zip-Datei; ohne Angabe: Downloads
    videos: bool = True


@app.post("/api/ecoreps/paket/export", dependencies=[api])
def ecoreps_package_export(body: EcorepsPackageExport) -> dict:
    """ecoreps-Bestand (Rohdaten, PDFs, Videos) als ZIP sichern; nur eigene Sicherung, ohne Login-Daten."""
    if DEMO:
        raise HTTPException(400, "Im Demo-Modus nicht verfügbar")
    if not ecoreps.jobs.start_export(body.ziel, body.videos):
        raise HTTPException(409, "Es läuft bereits eine ecoreps-Aufgabe")
    return {"ok": True}


class EcorepsPackageImport(BaseModel):
    pfad: str


@app.post("/api/ecoreps/paket/import", dependencies=[api])
def ecoreps_package_import(body: EcorepsPackageImport) -> dict:
    """ecoreps-Paket (ZIP) von einem anderen Rechner einlesen: danach ohne Download lesbar."""
    if DEMO:
        raise HTTPException(400, "Im Demo-Modus nicht verfügbar")
    if not ecoreps.jobs.start_import(body.pfad, on_done=lambda: _after_upload(core.load_config())):
        raise HTTPException(409, "Es läuft bereits eine ecoreps-Aufgabe")
    return {"ok": True}


class EcorepsSettings(BaseModel):
    loesungen: Literal["inline", "ende"] | None = None
    abschrift: bool | None = None
    videos: bool | None = None
    videolink: Literal["kursseite", "studyhub", "video"] | None = None
    videoqualitaet: Literal["360", "540", "720", "beste"] | None = None


@app.patch("/api/ecoreps/einstellungen", dependencies=[api])
def ecoreps_settings(body: EcorepsSettings) -> dict:
    """Lösungen unter der Aufgabe („inline“) oder am Kapitelende („ende“); Abschrift der Bilder durch Claude
    beim Abgleich (Textebene im PDF und Markdown-Fassung, verbraucht Claude-Kontingent); Videos laden
    (direkt in den Zielordner, nie an Tablets); was ein Klick auf eine Videokarte im PDF öffnet („videolink“:
    Kursseite im Browser, Tab in StudyHub oder nur das Video)."""
    return ecoreps.store.save_settings(body.model_dump(exclude_none=True))


class EcorepsVideoColumn(BaseModel):
    bereich: str
    videos: bool


@app.patch("/api/ecoreps/kurse/{kurs}/videos", dependencies=[api])
def ecoreps_video_column(kurs: str, body: EcorepsVideoColumn) -> dict:
    """Videos eines Bereichs laden oder auslassen (Speicher begrenzen)."""
    return ecoreps.store.set_video_column(_ecoreps_slug(kurs), body.bereich, body.videos)

