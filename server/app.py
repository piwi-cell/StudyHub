"""Lokale API der Mac-App. Sie ruft nur Funktionen des bestehenden ILIAS-Sync-Kerns auf.

Erreichbar nur über 127.0.0.1 und nur mit dem Sitzungs-Token, den die App beim Start
erzeugt: Andere Webseiten im Browser können die API so nicht ansprechen.
"""

import os
import re
import secrets
import sys
import threading
import tomllib
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "server"))
os.environ.setdefault("ILIAS_SYNC_APP", "1")
os.environ.setdefault("ILIAS_SYNC_PYTHON", sys.executable)


import keyring  # noqa: E402
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile  # noqa: E402
from fastapi.responses import FileResponse, RedirectResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import ai  # noqa: E402
import app_platform  # noqa: E402
import cards  # noqa: E402
import chat  # noqa: E402
import claude_cli  # noqa: E402
import cli  # noqa: E402
import core  # noqa: E402
import course_skills  # noqa: E402
import courses  # noqa: E402
import ecoreps.jobs  # noqa: E402
import ecoreps.store  # noqa: E402
import goodnotes  # noqa: E402
import integrations  # noqa: E402
import libraries  # noqa: E402
import markdown_docs  # noqa: E402
import projektpaket  # noqa: E402
import schedule  # noqa: E402
import search_index  # noqa: E402
import studyhub  # noqa: E402
import sync  # noqa: E402
import telegram_bot  # noqa: E402
import uploads  # noqa: E402
from core import APP_DIR, KEYCHAIN_SERVICE, MIRROR_DIR  # noqa: E402

TOKEN = os.environ.get("ILIAS_SYNC_TOKEN") or secrets.token_urlsafe(24)
DEMO = bool(os.environ.get("ILIAS_SYNC_HOME"))
UI_DIR = ROOT / "ui"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]

APP_DIR.mkdir(parents=True, exist_ok=True)
_sync_thread: threading.Thread | None = None
_sync_error: str | None = None
_index_wake = threading.Event()  # weckt die Aufnahme neuer Dateien in die Suche (z. B. nach einem Abgleich)
_stopping = threading.Event()
INDEX_INTERVAL = 600  # Sekunden zwischen zwei Durchläufen der Suchaufnahme


def search_index_worker() -> None:
    """Nimmt neue oder geänderte Kursdateien im Hintergrund in die Volltextsuche auf."""
    _index_wake.wait(5)  # App erst in Ruhe starten lassen
    while not _stopping.is_set():
        _index_wake.clear()
        try:
            if not sync_running():
                files = [(p, core.nfc(p.relative_to(MIRROR_DIR).as_posix())) for p in mirror_files()]
                if added := search_index.index_all(files, stop=_stopping.is_set):
                    core.log(f"Suche: {added} Dateien durchsuchbar gemacht")
                made = markdown_docs.ensure_all(files, stop=_stopping.is_set)  # Textfassung für die KI
                if made:
                    core.log(f"Markdown: {made} Dokumente als Markdown abgelegt")
                if added or made:  # neue oder geänderte Dateien: vorhandene Projektpakete auffrischen
                    projektpaket.refresh_existing(core.load_config())
        except Exception as error:  # der Hintergrund-Thread darf die App nie mitreißen
            core.log(f"Suche: Aufnahme fehlgeschlagen ({error})")
        _index_wake.wait(INDEX_INTERVAL)


def library_worker() -> None:
    """Misst die Auslastung der Bibliotheken, solange die App läuft (außer der launchd-Job misst schon)."""
    _stopping.wait(10)
    try:
        libraries.background_refresh()
    except Exception as error:  # der Hintergrund-Thread darf die App nie mitreißen
        core.log(f"Bibliotheken: Hintergrund-Job nicht aktualisiert ({error})")
    last_error = ""
    while not _stopping.is_set():
        try:
            if not libraries.background_active():
                libraries.sample()
            last_error = ""
        except libraries.LibraryError as error:
            if str(error) != last_error:  # nicht alle zehn Minuten dieselbe Meldung
                core.log(f"Bibliotheken: {error}")
            last_error = str(error)
        except Exception as error:  # der Hintergrund-Thread darf die App nie mitreißen
            core.log(f"Bibliotheken: Messung fehlgeschlagen ({error})")
        _stopping.wait(libraries.INTERVAL)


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
    if not DEMO:  # Demo-Modus und Tests rufen die Seite der UB und Telegram nie ab
        threading.Thread(target=schedule_refresh, daemon=True, name="abgleich-job").start()
        threading.Thread(target=library_worker, daemon=True, name="bibliotheken").start()
        threading.Thread(target=integrations.run_telegram_bot, args=(_stopping, {"bib": libraries.answer_bib}),
                         daemon=True, name="telegram-bot").start()
    yield
    _stopping.set()
    _index_wake.set()


app = FastAPI(title="StudyHub", lifespan=lifespan)


def check_token(request: Request, t: str | None = Query(None)) -> None:
    if not secrets.compare_digest(request.headers.get("x-app-token") or t or "", TOKEN):
        raise HTTPException(403, "Ungültiger Sitzungs-Token")


api = Depends(check_token)


# --- Hilfen -------------------------------------------------------------------


def sync_running() -> bool:
    if _sync_thread and _sync_thread.is_alive():
        return True
    if not sync.LOCK_FILE.exists():
        return False
    return app_platform.is_locked(sync.LOCK_FILE)  # läuft ein Abgleich aus dem Hintergrund-Job?


def mirror_path(relative: str) -> Path:
    path = (MIRROR_DIR / relative).resolve()
    if MIRROR_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, "Datei nicht gefunden")
    return path


def mirror_files(hidden: bool = False) -> list[Path]:
    """Dateien im Spiegel. In StudyHub ausgeblendete Dateien fehlen (überall in der App: Dokumente,
    Lernplan, Suche, MCP); hidden=True liefert nur diese."""
    if not MIRROR_DIR.exists():
        return []
    skip = studyhub.hidden_files()
    return [p for p in MIRROR_DIR.rglob("*")
            if p.is_file() and not p.name.startswith("~$")  # Office-Sperrdateien verschwinden jederzeit
            and not any(part.startswith(".") for part in p.relative_to(MIRROR_DIR).parts)
            and (core.nfc(p.relative_to(MIRROR_DIR).as_posix()) in skip) == hidden]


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


def provider_model(config: dict, provider: str) -> str | None:
    """In den Einstellungen gewähltes Modell eines Anbieters (Gemma wählt sein Modell selbst)."""
    return {ai.CLAUDE_ABO: config.get("claude_model"), "claude": config.get("claude_model"),
            "openai": config.get("openai_model"), "gemini": config.get("gemini_model")}.get(provider)


def ai_provider(config: dict) -> str:
    """Gewählter KI-Anbieter. Einmalige Umstellung: das Claude-Abo (headless) wird Standard."""
    if not config.get("abo_standard"):
        config["ai_provider"], config["abo_standard"] = ai.DEFAULT_PROVIDER, True
        core.save_config(config)
    return config.get("ai_provider", ai.DEFAULT_PROVIDER)


def cached_by_path() -> dict[str, dict]:
    return {e["path"]: e for e in ai.all_entries() if "path" in e}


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
    cards.rename_folder(old, new, cached_by_path())
    search_index.rename_folder(old, new)
    markdown_docs.rename_folder(old, new)
    projektpaket.rename_folder(old, new)
    course_skills.rename_folder(old, new)
    chat.rename_folder(old, new)
    core.log(f"Kurs umbenannt: {old} → {new} (Lernstand und KI-Ergebnisse übernommen)")


class IncludeNew(BaseModel):
    include_new: bool


@app.post("/api/courses/include-new", dependencies=[api])
def include_new(body: IncludeNew) -> dict:
    config = core.load_config()
    config["include_new_courses"] = body.include_new
    core.save_config(config)
    return {"ok": True}


# --- Dateien ------------------------------------------------------------------


@app.get("/api/files", dependencies=[api])
def list_files() -> dict:
    cached = cached_by_path()
    files = file_infos(mirror_files(), cached)
    files.sort(key=lambda f: (f["course"].casefold(), f["folder"].casefold(), f["name"].casefold()))
    return {"files": files}


@app.get("/api/file", dependencies=[api])
def get_file(path: str) -> FileResponse:
    file = mirror_path(path)
    return FileResponse(file, content_disposition_type="inline", filename=file.name)


@app.post("/api/reveal", dependencies=[api])
def reveal(body: dict) -> dict:
    config = core.load_config()
    file = mirror_path(body.get("path", ""))  # nur Dateien aus dem Spiegel, kein „../“
    target = Path(config["target_dir"]) / file.relative_to(MIRROR_DIR.resolve()) if config["target_dir"] else None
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
    target: Literal["telegram", "remarkable"]


@app.post("/api/share", dependencies=[api])
def share(body: ShareRequest) -> dict:
    file = mirror_path(body.path)
    try:
        if body.task == "original":
            if body.target != "remarkable":
                raise HTTPException(400, "Originaldateien gehen nur ans reMarkable")
            if file.suffix.lower() != ".pdf":
                raise HTTPException(400, "Ans reMarkable gehen nur PDFs")
            return {"ok": True, "via": integrations.send_remarkable(file)}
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
        return {"ok": True, "via": integrations.send_remarkable(pdf)}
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
        "telegram": config["telegram"],
        "goodnotes": config["goodnotes"],
        "goodnotes_available": goodnotes.find_app() is not None,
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
        "version": VERSION,
        "code_dir": str(ROOT),
        "folder_suggestions": folder_suggestions(),
    }


def folder_suggestions() -> list[dict]:
    """Zielordner-Vorschläge für den Einrichtungs-Assistenten, wie im Terminal-Assistenten."""
    suggestions = []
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
    config, state = core.load_config(), core.load_state()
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
            state["published"] = {}  # in den neuen Ordner alles einmal kopieren
    if body.interval in (30, 60):
        config["interval_minutes"] = body.interval
    if body.goodnotes is not None:
        config["goodnotes"] = body.goodnotes and goodnotes.find_app() is not None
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
    config = core.load_config()
    config["telegram"] = True
    config["telegram_bot"] = bot["username"]
    core.save_config(config)
    if who:
        try:
            telegram_bot.send(welcome)
        except telegram_bot.TelegramError as error:
            core.log(f"Telegram: Begrüßung nicht gesendet ({error})")
    return {"ok": True, "bot": bot["username"], "who": who}


@app.post("/api/telegram/disconnect", dependencies=[api])
def telegram_disconnect() -> dict:
    telegram_bot.remove()
    config = core.load_config()
    config["telegram"] = False
    config["telegram_bot"] = ""
    core.save_config(config)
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
    data = studyhub.overview(config, files, cached, studyhub.load_state(), karten=cards.load(),
                             exams=studyhub.load_exams(), hidden=[file_info(p, cached) for p in mirror_files(True)])
    # feste Anker (VL03, Ü04 …) wie im Projektpaket und in den MCP-Werkzeugen get_slide/get_task
    files_by_module = [f for detail in data["details"].values() for g in detail["dokumente"] for f in g["dateien"]]
    anchors = projektpaket.anchors_for([f["pfad"] for f in files_by_module])
    for f in files_by_module:
        f["anker"] = anchors.get(f["pfad"])
    data["skills"] = studyhub.load_skills()
    data["kursSkills"] = studyhub.escape_tree(course_skills.load())  # KI-Ausgaben nur maskiert ins HTML
    data["sync"] = {
        "configured": bool(config["uni_id"] and config["target_dir"]), "demo": DEMO, "running": sync_running(),
        "letzter": cli.last_sync_line(), "fehler": status["crawl_failures"],
    }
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


class SkillsUpdate(BaseModel):
    kurs: str
    skills: list[str] = Field(max_length=20)


@app.patch("/api/studyhub/skills", dependencies=[api])
def studyhub_skills(body: SkillsUpdate) -> dict:
    """Hinzugefügte Skills eines Kurses (eigene Tabs wie Glossar, Formelsammlung) dauerhaft merken."""
    try:
        return {"skills": studyhub.set_skills(_course(body.kurs), body.skills)}
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


class SkillCreate(BaseModel):
    kurs: str
    skill: str


@app.post("/api/studyhub/skill-erstellen", dependencies=[api])
def studyhub_skill_create(body: SkillCreate) -> dict:
    """Formelsammlung, Mindmap, Glossar oder Übungsaufgaben eines Kurses mit KI aus allen Kursdokumenten."""
    course = _course(body.kurs)
    config = core.load_config()
    provider = ai_provider(config)
    files = [(p, core.nfc(p.relative_to(MIRROR_DIR).as_posix())) for p in mirror_files()]
    try:
        course_skills.create(course, body.skill, files, provider, provider_model(config, provider))
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None
    return {"ok": True}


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


class CardReview(BaseModel):
    id: str
    bewertung: Literal["nochmal", "schwer", "gewusst"]


@app.post("/api/cards/review", dependencies=[api])
def cards_review(body: CardReview) -> dict:
    """Bewertung einer Karteikarte speichern (SM-2); liefert die Tage bis zur nächsten Wiederholung."""
    try:
        result = cards.review(body.id, body.bewertung)
    except cards.CardError as error:
        raise HTTPException(400, str(error)) from None
    return {"ok": True, "inTagen": result["interval"], "faellig": result["due"]}


def _course(name: str) -> str:
    """Nur Kurse mit Dateien im Spiegel (wie in StudyHub)."""
    if name not in {f["course"] for f in list_files()["files"]}:
        raise HTTPException(404, "Kurs nicht gefunden")
    return name


# --- Chat mit Claude zum Dokument oder Kurs -----------------------------------


class ChatRequest(BaseModel):
    kurs: str
    pfad: str | None = None
    text: str = Field(min_length=1, max_length=4000)


def _chat_target(kurs: str, pfad: str | None) -> tuple[str, Path | None, str | None]:
    """Kurs und (falls angegeben) Dokument des Chats; das Dokument muss im Kurs liegen."""
    course = _course(kurs)
    if not pfad:
        return course, None, None
    path = mirror_path(pfad)
    relative = core.nfc(path.relative_to(MIRROR_DIR.resolve()).as_posix())
    if relative.split("/", 1)[0] != course:
        raise HTTPException(404, "Datei nicht gefunden")
    return course, path, relative


def _chat_ready(provider: str) -> str:
    """Leer, wenn der Chat antworten kann; sonst der Hinweis für das Panel."""
    if provider != ai.CLAUDE_ABO:
        return ""
    status = claude_cli.status()
    if not status["installed"]:
        return "Claude Code ist nicht installiert (StudyHub-Installer erneut ausführen)."
    return "" if status["logged_in"] else "Erst bei Claude anmelden: Einstellungen › KI › Claude (Abo)."


@app.get("/api/chat", dependencies=[api])
def chat_history(kurs: str, pfad: str | None = None) -> dict:
    course, _, relative = _chat_target(kurs, pfad)
    return {"kontext": chat.label(course, relative), "verlauf": chat.history(course, relative),
            "anmelden": _chat_ready(ai_provider(core.load_config()))}


@app.post("/api/chat", dependencies=[api])
def chat_ask(body: ChatRequest) -> dict:
    """Frage an Claude zum Dokument (pfad) oder zum ganzen Kurs; der Verlauf wird gespeichert."""
    course, path, relative = _chat_target(body.kurs, body.pfad)
    config = core.load_config()
    provider = ai_provider(config)
    files = [(p, core.nfc(p.relative_to(MIRROR_DIR).as_posix())) for p in mirror_files()] if not path else []
    try:
        return chat.ask(course, body.text, files, provider, provider_model(config, provider), path, relative)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


@app.delete("/api/chat", dependencies=[api])
def chat_clear(kurs: str, pfad: str | None = None) -> dict:
    course, _, relative = _chat_target(kurs, pfad)
    chat.clear(course, relative)
    return {"ok": True}


@app.post("/api/cards/import", dependencies=[api])
def cards_import(kurs: Annotated[str, Form()], file: Annotated[UploadFile, File()]) -> dict:
    """Karten aus einer Textdatei (Anki: „Notizen als Text“, oder eigene Liste mit Tabulator)."""
    data = file.file.read(5_000_001)
    if len(data) > 5_000_000:
        raise HTTPException(400, "Datei größer als 5 MB")
    try:
        parsed = cards.parse_text(data.decode("utf-8", errors="replace"))
        return cards.add_cards(_course(kurs), parsed, f"Textdatei · {file.filename or 'Import'}")
    except cards.CardError as error:
        raise HTTPException(400, str(error)) from None


@app.get("/api/cards/export", dependencies=[api])
def cards_export(kurs: str) -> Response:
    """Alle Karten eines Kurses als Textdatei für Anki (Datei › Importieren)."""
    text = cards.to_text(cards.all_for_course(_course(kurs), cached_by_path()))
    name = quote(f"Karten {kurs}.txt")
    return Response(text, media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"})


DOWNLOADS = app_platform.downloads_dir()


class CardsExport(BaseModel):
    kurs: str


@app.post("/api/cards/export", dependencies=[api])
def cards_export_file(body: CardsExport) -> dict:
    """Wie GET, aber als Datei im Download-Ordner (im App-Fenster gibt es keine Browser-Downloads)."""
    found = cards.all_for_course(_course(body.kurs), cached_by_path())
    if not found:
        raise HTTPException(400, "Dieser Kurs hat noch keine Karteikarten")
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    base = re.sub(r"[/:\x00-\x1f]", "-", f"Karten {body.kurs}")[:150]
    path, n = DOWNLOADS / f"{base}.txt", 2
    while path.exists():
        path, n = DOWNLOADS / f"{base} ({n}).txt", n + 1
    path.write_text(cards.to_text(found), encoding="utf-8")
    app_platform.reveal(path)
    core.log(f"Karten: {len(found)} aus {body.kurs} nach {path.name} exportiert")
    return {"ok": True, "datei": path.name, "karten": len(found)}


@app.get("/api/anki/status", dependencies=[api])
def anki_status() -> dict:
    return integrations.anki_status()


class AnkiImport(BaseModel):
    kurs: str
    deck: str = Field(min_length=1, max_length=300)


@app.post("/api/anki/import", dependencies=[api])
def anki_import(body: AnkiImport) -> dict:
    """Karten eines Anki-Decks über AnkiConnect übernehmen (Lernstand beginnt in StudyHub neu)."""
    kurs = _course(body.kurs)
    try:
        found = integrations.anki_cards(body.deck)
    except integrations.AnkiError as error:
        raise HTTPException(400, str(error)) from None
    if not found:
        raise HTTPException(400, f"Im Deck „{body.deck}“ sind keine Karten mit Vorder- und Rückseite")
    return cards.add_cards(kurs, [(cards.plain(f), cards.plain(b)) for f, b in found], f"Anki · {body.deck}")


class AnkiExport(BaseModel):
    kurs: str


@app.post("/api/anki/export", dependencies=[api])
def anki_export(body: AnkiExport) -> dict:
    """Alle Karten eines Kurses über AnkiConnect nach Anki (Deck „StudyHub::<Kurs>“)."""
    found = cards.all_for_course(_course(body.kurs), cached_by_path())
    if not found:
        raise HTTPException(400, "Dieser Kurs hat noch keine Karteikarten")
    try:
        return integrations.anki_export(body.kurs, found)
    except integrations.AnkiError as error:
        raise HTTPException(400, str(error)) from None


@app.get("/api/libraries", dependencies=[api])
def libraries_overview() -> dict:
    """Auslastung der Bibliotheksbereiche: aktueller Stand und Verlauf je Wochentag/Stunde."""
    return {**libraries.overview(), "demo": DEMO}


@app.post("/api/libraries/refresh", dependencies=[api])
def libraries_refresh() -> dict:
    """Jetzt messen (höchstens einmal pro Minute, die UB aktualisiert seltener)."""
    data = libraries.overview()
    if data["stand"] and data["alterMinuten"] is not None and data["alterMinuten"] < 1:
        return {"neu": False, **data, "demo": DEMO}
    try:
        result = libraries.sample()
    except libraries.LibraryError as error:
        raise HTTPException(502, str(error)) from None
    return {"neu": result["neu"], **libraries.overview(), "demo": DEMO}


class LibraryBackground(BaseModel):
    aktiv: bool


@app.patch("/api/libraries/background", dependencies=[api])
def libraries_background(body: LibraryBackground) -> dict:
    """Messen auch bei geschlossener App (launchd-Job alle fünf Minuten)."""
    if DEMO:
        raise HTTPException(400, "Im Demo-Modus nicht verfügbar")
    libraries.background_start() if body.aktiv else libraries.background_stop()
    return {"aktiv": libraries.background_active()}


class LibraryAlerts(BaseModel):
    aktiv: bool | None = None
    schwelle: int | None = Field(None, ge=50, le=100)
    bereiche: list[str] | None = None


@app.patch("/api/libraries/alerts", dependencies=[api])
def libraries_alerts(body: LibraryAlerts) -> dict:
    """Telegram-Meldung, wenn ein Bereich voll wird und wenn dort wieder Platz ist."""
    if body.aktiv and not core.load_config()["telegram"]:
        raise HTTPException(400, "Erst Telegram verbinden")
    libraries.save_alert_settings(body.aktiv, body.schwelle, body.bereiche)
    return libraries.telegram_status()


@app.post("/api/libraries/telegram", dependencies=[api])
def libraries_telegram() -> dict:
    """Den aktuellen Stand an Telegram schicken (wie die Antwort auf /bib)."""
    if not core.load_config()["telegram"]:
        raise HTTPException(400, "Erst Telegram verbinden")
    try:
        telegram_bot.send(libraries.status_text())
    except telegram_bot.TelegramError as error:
        raise HTTPException(400, f"Telegram: {error}") from None
    return {"ok": True}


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
        state = core.load_state()
        sync.publish(config, state)
        core.save_state(state)
    _index_wake.set()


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


@app.post("/api/ecoreps/anmelden", dependencies=[api])
def ecoreps_login(body: EcorepsCourse) -> dict:
    """Öffnet ein Browserfenster für die Anmeldung bei ecoreps (StudyHub sieht kein Passwort)."""
    if DEMO:
        raise HTTPException(400, "Im Demo-Modus nicht verfügbar")
    if not ecoreps.jobs.start_login(_ecoreps_slug(body.kurs)):
        raise HTTPException(409, "Es läuft bereits eine ecoreps-Aufgabe")
    return {"gestartet": True}


@app.post("/api/ecoreps/abgleich", dependencies=[api])
def ecoreps_sync(body: EcorepsCourse) -> dict:
    """Kurs abgleichen: geänderte Kapitel holen und als PDF unter <Kurs>/ecoreps/ ablegen."""
    if DEMO:
        raise HTTPException(400, "Im Demo-Modus nicht verfügbar")
    slug = _ecoreps_slug(body.kurs)
    if slug not in ecoreps.store.course_folders():
        raise HTTPException(400, "Kurs ist noch keinem Kursordner zugeordnet")
    if not ecoreps.jobs.start_sync(slug, on_done=lambda: _after_upload(core.load_config())):
        raise HTTPException(409, "Es läuft bereits eine ecoreps-Aufgabe")
    return {"gestartet": True}


@app.post("/api/ecoreps/stopp", dependencies=[api])
def ecoreps_stop() -> dict:
    """Laufenden Abgleich nach dem aktuellen Kapitel beenden."""
    ecoreps.jobs.stop()
    return {"ok": True}


class EcorepsSettings(BaseModel):
    loesungen: Literal["inline", "ende"] | None = None
    abschrift: bool | None = None
    videos: bool | None = None


@app.patch("/api/ecoreps/einstellungen", dependencies=[api])
def ecoreps_settings(body: EcorepsSettings) -> dict:
    """Lösungen unter der Aufgabe („inline“) oder am Kapitelende („ende“); Abschrift der Bilder durch Claude
    beim Abgleich (Textebene im PDF und Markdown-Fassung, verbraucht Claude-Kontingent); Videos laden
    (direkt in den Zielordner, nie an Tablets)."""
    return ecoreps.store.save_settings(body.model_dump(exclude_none=True))


class EcorepsVideoColumn(BaseModel):
    bereich: str
    videos: bool


@app.patch("/api/ecoreps/kurse/{kurs}/videos", dependencies=[api])
def ecoreps_video_column(kurs: str, body: EcorepsVideoColumn) -> dict:
    """Videos eines Bereichs laden oder auslassen (Speicher begrenzen)."""
    return ecoreps.store.set_video_column(_ecoreps_slug(kurs), body.bereich, body.videos)

