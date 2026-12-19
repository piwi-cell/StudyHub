"""Registry der Bausteine: Ein/Aus, Einhängen der Router, Lebenszyklus, Hooks.

Die Liste REGISTRY ist fest (keine automatische Erkennung). Router aller Bausteine sind immer eingehängt;
ist ein Baustein aus, antworten seine Routen mit 404, er startet keinen Thread, seine Telegram-Befehle
schweigen. Schalten wirkt ohne Neustart. Zustand in config.json unter features.<id>.enabled.
"""

import ast
import threading
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request

import app_platform
import core
import deps
import events
from features import artefakte, cards, chat, ecoreps, eingang, lernseiten, libraries, reader
from features.contract import ID_PATTERN, KINDS, Context, ContractError, CourseView, Feature

REGISTRY: list[Feature] = [artefakte.FEATURE, cards.FEATURE, chat.FEATURE, ecoreps.FEATURE, eingang.FEATURE,
                           lernseiten.FEATURE, libraries.FEATURE, reader.FEATURE]
VERSION_FILE = "feature.json"
PACKAGE_DIR = Path(__file__).resolve().parent

_lock = threading.Lock()
_stops: dict[str, threading.Event] = {}  # laufende Bausteine: id -> Stopp-Signal ihres Threads
_app_stopping = threading.Event()
_reported: set[str] = set()  # fehlende Fähigkeiten nur einmal protokollieren


# --- Prüfung der Deklaration ------------------------------------------------------


def _has_token_check(dependant) -> bool:
    return any(d.call is deps.check_token or _has_token_check(d) for d in dependant.dependencies)


def validate(registry: list[Feature]) -> None:
    """Bricht ab, wenn ein Baustein den Vertrag verletzt (beim Start der App, nicht erst beim Aufruf)."""
    seen: set[str] = set()
    for feature in registry:
        if not ID_PATTERN.match(feature.id):
            raise ContractError(f"Ungültige Baustein-ID: {feature.id!r}")
        if feature.id in seen:
            raise ContractError(f"Baustein doppelt registriert: {feature.id}")
        seen.add(feature.id)
        if feature.kind not in KINDS:
            raise ContractError(f"{feature.id}: unbekannte Art {feature.kind!r}")
        if unknown := set(feature.events) - set(events.KINDS):
            raise ContractError(f"{feature.id}: unbekannte Ereignisse {sorted(unknown)}")
        for route in feature.router.routes if feature.router else ():
            if not _has_token_check(route.dependant):
                raise ContractError(f"{feature.id}: Route {route.path} prüft den Sitzungs-Token nicht")
    telegram_commands(registry, demo=False)  # doppelte Befehle fallen hier auf


def imported_features(feature_id: str) -> set[str]:
    """Andere Bausteine und app, die ein Baustein importiert (AST, für den Vertragstest)."""
    found: set[str] = set()
    for path in (PACKAGE_DIR / feature_id).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else [])
            for name in names:
                parts = name.split(".")
                if parts[0] == "app" or (parts[0] == "features" and len(parts) > 1 and parts[1] not in
                                         ("contract", feature_id)):
                    found.add(name)
    return found


# --- Ein/Aus ---------------------------------------------------------------------


def get(feature_id: str, registry: list[Feature] | None = None) -> Feature:
    for feature in REGISTRY if registry is None else registry:
        if feature.id == feature_id:
            return feature
    raise KeyError(feature_id)


def enabled(feature: Feature, config: dict | None = None) -> bool:
    """Eingeschaltet laut config.json; fehlt der Eintrag, gilt default_enabled."""
    entry = (config or core.load_config()).get("features", {}).get(feature.id, {})
    return bool(entry.get("enabled", feature.default_enabled))


def missing(feature: Feature) -> list[str]:
    """Fähigkeiten aus requires, die diese Plattform nicht hat."""
    have = app_platform.capabilities().as_dict()
    return [name for name in feature.requires if not have.get(name)]


def active(feature: Feature, config: dict | None = None) -> bool:
    """Eingeschaltet und auf dieser Plattform lauffähig."""
    if not enabled(feature, config):
        return False
    if lacking := missing(feature):
        if feature.id not in _reported:
            _reported.add(feature.id)
            core.log(f"{feature.name}: bleibt aus, es fehlt {', '.join(lacking)}")
        return False
    return True


def active_ids(registry: list[Feature] | None = None) -> list[str]:
    config = core.load_config()
    return [f.id for f in (REGISTRY if registry is None else registry) if active(f, config)]


def adopt_installation(registry: list[Feature] | None = None) -> None:
    """Bestandsübernahme beim Start: Jeder Baustein ohne Schalter bekommt einen festen. War er früher fester
    Teil von StudyHub (existed_before) und ist die Installation schon eingerichtet (Uni-ID), bleibt er an;
    sonst gilt default_enabled. Danach entscheidet nur noch der Katalog."""
    config = core.load_config()
    entries = config.get("features", {})
    pending = [f for f in (REGISTRY if registry is None else registry) if "enabled" not in entries.get(f.id, {})]
    if not pending:
        return
    existing = bool(config.get("uni_id"))
    decided = {f.id: (f.existed_before and existing) or f.default_enabled for f in pending}

    def write(c: dict) -> None:
        for feature_id, on in decided.items():
            c.setdefault("features", {}).setdefault(feature_id, {}).setdefault("enabled", on)

    core.update_config(write)
    kept = [f.name for f in pending if decided[f.id]]
    if kept:
        core.log(f"Bausteine: aus der bisherigen Installation übernommen: {', '.join(kept)}")


# Startpakete im Einrichtungsassistenten: Name -> welche Bausteine an sind
PACKS = {
    "dateien": lambda feature: False,  # nur der Kern: Abgleich, Dateien, Weitergabe
    "lernen": lambda feature: feature.kind == "werkzeug",
    "alles": lambda feature: True,
}


PACK_NAMES = {"dateien": "Nur Dateien", "lernen": "Lernen", "alles": "Alles"}  # wie im Assistenten


def apply_pack(name: str, registry: list[Feature] | None = None) -> None:
    """Schaltet die Bausteine nach einem Startpaket; nur tatsächliche Änderungen lösen Start/Stopp aus."""
    choose = PACKS[name]
    config = core.load_config()
    for feature in REGISTRY if registry is None else registry:
        if enabled(feature, config) != choose(feature):
            set_enabled(feature, choose(feature), f"Startpaket „{PACK_NAMES[name]}“")


def catalog(registry: list[Feature] | None = None) -> list[dict]:
    """Einträge für den Katalog in den Einstellungen (GET /api/features)."""
    config = core.load_config()
    return [{"id": f.id, "name": f.name, "kind": f.kind, "description": f.description,
             "enabled": enabled(f, config), "active": active(f, config), "missing": missing(f)}
            for f in (REGISTRY if registry is None else registry)]


def set_enabled(feature: Feature, on: bool, why: str = "") -> None:
    """Schaltet ohne Neustart: speichert den Schalter, startet bzw. stoppt den Hintergrund-Thread.
    why nennt im Protokoll, wer geschaltet hat (z. B. „Einstellungen“), damit sich das später nachvollziehen lässt."""
    core.update_config(lambda c: c.setdefault("features", {}).setdefault(feature.id, {}).update(enabled=on))
    core.log(f"{feature.name}: {'eingeschaltet' if on else 'ausgeschaltet'}" + (f" ({why})" if why else ""))
    if on and feature.events:
        events.reset(consumer(feature))  # Ereignisse aus der Zeit, in der er aus war, nicht nachliefern
    if on and not _app_stopping.is_set() and active(feature):
        _launch(feature)
    elif not on:
        _halt(feature)
        if feature.on_disable:
            try:
                feature.on_disable(context(feature))
            except Exception as error:  # Ausschalten muss immer gelingen
                core.log(f"{feature.name}: Abschalten unvollständig ({error})")


def courses_off(feature: Feature, config: dict | None = None) -> list[str]:
    """Kursordner, in denen der (sonst eingeschaltete) Baustein ausgeblendet ist."""
    entry = (config or core.load_config()).get("features", {}).get(feature.id, {})
    return list(entry.get("kurse_aus", []))


def set_course(feature: Feature, course: str, on: bool) -> None:
    """Baustein in einem Kurs ein- oder ausblenden (Tab, Kachel, Beiträge); Daten und Hintergrundarbeit bleiben."""
    def write(config: dict) -> None:
        entry = config.setdefault("features", {}).setdefault(feature.id, {})
        off = set(entry.get("kurse_aus", [])) - {course}
        entry["kurse_aus"] = sorted(off if on else off | {course})

    core.update_config(write)
    core.log(f"{feature.name}: in {course} {'eingeblendet' if on else 'ausgeblendet'}")


def off_by_course() -> dict[str, list[str]]:
    """Kursordner -> IDs der dort ausgeblendeten Bausteine (für die Oberfläche)."""
    config, result = core.load_config(), {}
    for feature in REGISTRY:
        for course in courses_off(feature, config):
            result.setdefault(course, []).append(feature.id)
    return result


def _rename_course_switch(old: str, new: str) -> None:
    def write(config: dict) -> None:
        for entry in config.get("features", {}).values():
            if old in entry.get("kurse_aus", []):
                entry["kurse_aus"] = sorted(set(entry["kurse_aus"]) - {old} | {new})

    core.update_config(write)


# --- Kontext, Migration, Start ----------------------------------------------------


def context(feature: Feature, stopping: threading.Event | None = None) -> Context:
    data_dir = core.APP_DIR / feature.id
    data_dir.mkdir(parents=True, exist_ok=True)
    return Context(data_dir=data_dir, demo=deps.DEMO, stopping=stopping or threading.Event(),
                   log=lambda message: core.log(f"{feature.name}: {message}"))


def data_version(feature: Feature) -> int:
    """Stand der Daten in APP_DIR/<id>/feature.json; fehlt die Datei, 0 (Altbestand vor dem Umzug)."""
    return int(core.load_json(core.APP_DIR / feature.id / VERSION_FILE, {"data_version": 0})["data_version"])


def migrate(feature: Feature) -> None:
    """Hebt die Daten einmal auf feature.data_version; danach ist ein weiterer Aufruf wirkungslos."""
    old = data_version(feature)
    if old >= feature.data_version:
        return
    ctx = context(feature)
    if feature.migrate:
        feature.migrate(ctx, old)
    core.save_json(ctx.data_dir / VERSION_FILE, {"data_version": feature.data_version})
    if feature.migrate:
        ctx.log(f"Daten von Version {old} auf {feature.data_version} gebracht")


def _launch(feature: Feature) -> None:
    """Migration und Hintergrund-Thread eines aktiven Bausteins; Fehler bleiben im Baustein."""
    try:
        migrate(feature)
    except Exception as error:  # ein Baustein darf die App nie mitreißen
        core.log(f"{feature.name}: Migration fehlgeschlagen ({error})")
        return
    if not feature.start or (deps.DEMO and not feature.run_in_demo):
        return
    with _lock:
        if feature.id in _stops:
            return
        stop = _stops[feature.id] = threading.Event()
    ctx = context(feature, stop)

    def run() -> None:
        try:
            feature.start(ctx)
        except Exception as error:  # der Hintergrund-Thread darf die App nie mitreißen
            ctx.log(f"Hintergrundarbeit abgebrochen ({error})")
        finally:
            with _lock:
                if _stops.get(feature.id) is stop:
                    del _stops[feature.id]

    threading.Thread(target=run, daemon=True, name=f"baustein-{feature.id}").start()


def _halt(feature: Feature) -> None:
    with _lock:
        stop = _stops.pop(feature.id, None)
    if stop:
        stop.set()


def running() -> list[str]:
    with _lock:
        return sorted(_stops)


def start_all() -> None:
    """Beim Start der App: jeden aktiven Baustein migrieren und starten."""
    _app_stopping.clear()
    adopt_installation()
    config = core.load_config()
    for feature in REGISTRY:
        if active(feature, config):
            _launch(feature)


def stop_all() -> None:
    _app_stopping.set()
    for feature in REGISTRY:
        _halt(feature)


# --- Einhängen und Hooks -----------------------------------------------------------


def mount(app: FastAPI, registry: list[Feature] | None = None) -> None:
    """Hängt die Router aller Bausteine ein (immer, auch abgeschaltete: Router lassen sich zur Laufzeit
    nicht sauber entfernen). Erst Token prüfen (403), dann Ein/Aus (404)."""
    registry = REGISTRY if registry is None else registry
    validate(registry)
    for feature in registry:
        if feature.router:
            app.include_router(feature.router, dependencies=[Depends(_guard(feature))])


def _guard(feature: Feature):
    def guard(request: Request, _token: None = deps.api) -> None:
        if not active(feature):
            raise HTTPException(404, f"{feature.name} ist ausgeschaltet")
        request.state.feature_context = context(feature)  # für contract.feature_context
    return guard


def telegram_commands(registry: list[Feature] | None = None, demo: bool | None = None) -> dict:
    """Befehle aller Bausteine für den Telegram-Bot. Ein ausgeschalteter Baustein antwortet mit Hinweis."""
    demo = deps.DEMO if demo is None else demo
    commands: dict = {}
    for feature in REGISTRY if registry is None else registry:
        if demo and not feature.run_in_demo:
            continue
        for name, handler in feature.telegram.items():
            if name in commands:
                raise ContractError(f"Telegram-Befehl /{name} doppelt ({feature.id})")
            commands[name] = _telegram_guard(feature, handler)
    return commands


def _telegram_guard(feature: Feature, handler):
    def answer(text: str) -> str:
        return handler(context(feature), text) if active(feature) else f"{feature.name} ist in StudyHub ausgeschaltet."
    return answer


def course_renamed(old: str, new: str) -> None:
    """Kursordner umbenannt: jeder Baustein mit Daten zum Kurs zieht mit (auch abgeschaltete, damit beim
    Wiedereinschalten nichts verwaist)."""
    _rename_course_switch(old, new)
    for feature in REGISTRY:
        if feature.on_course_renamed:
            try:
                feature.on_course_renamed(context(feature), old, new)
            except Exception as error:  # ein Baustein darf die Umbenennung nicht abbrechen
                core.log(f"{feature.name}: Umbenennung nicht übernommen ({error})")


def consumer(feature: Feature) -> str:
    return f"baustein:{feature.id}"


def deliver_events(registry: list[Feature] | None = None) -> int:
    """Stellt offene Ereignisse an aktive Bausteine zu (Reihenfolge wie eingereiht). Ein Fehler im Handler
    wird protokolliert, das Ereignis gilt trotzdem als zugestellt (sonst bliebe die Warteschlange hängen).
    Liefert die Zahl der Zustellungen."""
    config, delivered = core.load_config(), 0
    for feature in REGISTRY if registry is None else registry:
        if not feature.events or not active(feature, config):
            continue
        name = consumer(feature)
        found, last = events.fetch(name, set(feature.events))
        ctx = context(feature) if found else None
        for event in found:
            try:
                feature.events[event["kind"]](ctx, event)
            except Exception as error:  # ein Baustein darf die Zustellung an andere nicht aufhalten
                core.log(f"{feature.name}: Ereignis {event['kind']} nicht verarbeitet ({error})")
            events.ack(name, event["id"])
            delivered += 1
        events.ack(name, last)
    return delivered


def overview(course: str, files: list[dict], ai_entries: dict[str, dict]) -> dict[str, dict]:
    """Beiträge aktiver Bausteine zu /api/studyhub für einen Kurs, nach Baustein-ID. files: sichtbare Dateien
    des Kurses wie /api/files; ai_entries: Pfad → KI-Cache-Eintrag."""
    config = core.load_config()
    view = CourseView(name=course, files=files, ai_entries=ai_entries)
    result = {}
    for feature in REGISTRY:
        if feature.overview and active(feature, config) and course not in courses_off(feature, config):
            try:
                result[feature.id] = feature.overview(context(feature), view)
            except Exception as error:  # die Übersicht muss auch ohne den Beitrag laden
                core.log(f"{feature.name}: Übersicht nicht berechnet ({error})")
    return result
