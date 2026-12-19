"""Baustein „Eingang“: Dateien in StudyHub ablegen, die KI sortiert sie ein (Werkzeug).

Dateien landen per Ziehen und Ablegen (überall außerhalb eines Kurses), über den nativen Dialog oder über den
Eingangsordner <Zielordner>/Eingang (z. B. als Download-Ziel im Browser) im Eingang.
Ein Hintergrund-Thread lässt die eingestellte KI Kurs (oder „Allgemein“) und Kategorie wählen, je Anfrage bis zu
acht Dateien, bei Claude mit Haiku. Eindeutiges wird gleich nach <Kurs>/Eigene Dateien/<Kategorie>/ abgelegt
(Rückgängig möglich), Unsicheres wartet mit dem Vorschlag auf die Person. Ordner und ZIPs behalten ihre
Gliederung (uploads.import_tree); die KI bestimmt dort nur den Kurs.
Fachlogik in logic.py. Daten: APP_DIR/eingang/ (eingang.json, wartend/).
"""

import threading
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

import app_platform
import core
import deps
import sync
import uploads
from features.contract import Context, Feature, FeatureContext
from features.eingang import logic

router = APIRouter(dependencies=[deps.api])
_wake = threading.Event()  # neue Einträge: Hintergrund-Thread sofort wecken
POLL = 5  # Sekunden zwischen zwei Blicken in den Eingangsordner


class Paths(BaseModel):
    paths: list[str]


class Target(BaseModel):
    kurs: str
    kategorie: str = "Sonstiges"


def _view(ctx: Context) -> dict:
    items = sorted(logic.entries(ctx.data_dir), key=lambda e: e["zeit"], reverse=True)
    known = logic.courses(deps.mirror_files())
    folder = logic.watch_dir(core.load_config())
    return {"eintraege": items, "kurse": list(known), "kategorien": list(logic.CATEGORIES),
            "ordner": str(folder) if folder else None}


def _accepted(ctx: Context, added: list[dict], errors: list[str]) -> dict:
    if not added:
        raise HTTPException(400, "; ".join(errors) or "Keine Datei erhalten")
    _wake.set()
    ctx.log(f"{len(added)} {'Eintrag' if len(added) == 1 else 'Einträge'} angenommen")
    return {"angenommen": len(added), "fehler": errors}


def _published() -> None:
    # wie nach einem Upload: gleich in den Zielordner kopieren, wenn kein Abgleich läuft (sonst übernimmt der)
    if sync.LOCK_FILE.exists() and app_platform.is_locked(sync.LOCK_FILE):
        return
    try:
        config = core.load_config()
        state = core.load_state()
        sync.publish(config, state)
        core.save_state(state)
    except Exception as error:  # Ablegen ist erledigt; Kopieren holt der nächste Abgleich nach
        core.log(f"Eingang: Zielordner nicht aktualisiert ({error})")


@router.get("/api/eingang")
def listing(ctx: FeatureContext) -> dict:
    return _view(ctx)


@router.post("/api/eingang")
def receive(ctx: FeatureContext, files: Annotated[list[UploadFile], File()]) -> dict:
    """Abgelegte Dateien (Ziehen und Ablegen) annehmen; einsortiert wird im Hintergrund."""
    added, errors = [], []
    for upload in files:
        try:
            added.append(logic.add_file(ctx.data_dir, upload.filename or "",
                                        iter(lambda u=upload: u.file.read(1 << 20), b"")))
        except uploads.UploadError as error:
            errors.append(str(error))
    return _accepted(ctx, added, errors)


@router.post("/api/eingang/pfade")
def receive_paths(ctx: FeatureContext, body: Paths) -> dict:
    """Dateien oder Ordner aus dem nativen Dialog der App. Dateien werden kopiert (das Original bleibt),
    Ordner beim Ablegen mit Gliederung übernommen."""
    added, errors = [], []
    for raw in body.paths:
        path = Path(raw).expanduser()
        try:
            if path.is_dir():
                added.append(logic.add_folder(ctx.data_dir, path))
            elif path.is_file():
                with open(path, "rb") as source:
                    added.append(logic.add_file(ctx.data_dir, path.name, iter(lambda: source.read(1 << 20), b"")))
            else:
                errors.append(f"{path.name}: nicht gefunden")
        except (uploads.UploadError, logic.InboxError, OSError) as error:
            errors.append(str(error))
    return _accepted(ctx, added, errors)


class Course(BaseModel):
    kurs: str


@router.post("/api/eingang/kurs")
def sort_course(ctx: FeatureContext, body: Course) -> dict:
    """Lose eigene Dateien eines Kurses von der KI einsortieren lassen (Knopf im Tab „Dokumente“)."""
    if body.kurs not in logic.courses(deps.mirror_files()) or body.kurs == logic.GENERAL:
        raise HTTPException(400, f"Unbekannter Kurs: {body.kurs}")
    try:
        added = logic.add_unsorted(ctx.data_dir, body.kurs)
    except logic.InboxError as error:
        raise HTTPException(400, str(error)) from None
    _wake.set()
    return {"angenommen": len(added)}


@router.post("/api/eingang/ordner/zeigen")
def show_folder() -> dict:
    """Eingangsordner im Finder öffnen (wird bei Bedarf angelegt)."""
    folder = logic.watch_dir(core.load_config())
    if folder is None:
        raise HTTPException(400, "Erst einen Zielordner wählen (Einstellungen › Abgleich)")
    folder.mkdir(parents=True, exist_ok=True)
    app_platform.open_path(folder)
    return {"ok": True, "ordner": str(folder)}


@router.post("/api/eingang/{entry_id}/ablegen")
def place(ctx: FeatureContext, entry_id: str, body: Target) -> dict:
    """Wartenden Eintrag von Hand einsortieren (Kurs und Kategorie wie gewählt)."""
    if body.kurs not in logic.courses(deps.mirror_files()):
        raise HTTPException(400, f"Unbekannter Kurs: {body.kurs}")
    try:
        entry = logic.place(ctx.data_dir, core.load_config(), entry_id, body.kurs, body.kategorie)
    except (logic.InboxError, uploads.UploadError) as error:
        raise HTTPException(400, str(error)) from None
    _published()
    return entry


@router.post("/api/eingang/{entry_id}/rueckgaengig")
def undo(ctx: FeatureContext, entry_id: str) -> dict:
    try:
        return logic.undo(ctx.data_dir, entry_id)
    except logic.InboxError as error:
        raise HTTPException(400, str(error)) from None


@router.delete("/api/eingang/{entry_id}")
def discard(ctx: FeatureContext, entry_id: str) -> dict:
    try:
        logic.discard(ctx.data_dir, entry_id)
    except logic.InboxError as error:
        raise HTTPException(400, str(error)) from None
    return {"ok": True}


def process(ctx: Context) -> int:
    """Einmal alle offenen Einträge einordnen (Hintergrund-Thread; in Tests direkt aufgerufen)."""
    config = core.load_config()
    provider = deps.ai_provider(config)
    model = logic.model_for(provider, deps.provider_model(config, provider))
    placed = logic.process(ctx.data_dir, config, deps.mirror_files(), provider, model, ctx.log)
    if placed:
        ctx.log(f"{placed} {'Datei' if placed == 1 else 'Dateien'} einsortiert")
        _published()
    return placed


def start(ctx: Context) -> None:
    """Schaut alle POLL Sekunden in den Eingangsordner und ordnet neue Einträge ein (sofort, wenn geweckt).
    Nach einem Neustart kommen abgebrochene Prüfungen wieder dran. Läuft nur, solange die App offen ist;
    was in der Zwischenzeit im Eingangsordner landet, übernimmt sie beim nächsten Start."""
    _wake.set()
    seen: dict = {}
    while not ctx.stopping.is_set():
        woke = _wake.wait(POLL)
        _wake.clear()
        try:
            folder = logic.watch_dir(core.load_config())
            if folder is not None:
                folder.mkdir(parents=True, exist_ok=True)
                woke = bool(logic.scan_folder(ctx.data_dir, folder, seen, ctx.log)) or woke
            if woke:
                process(ctx)
        except Exception as error:  # der Hintergrund-Thread darf die App nie mitreißen
            ctx.log(f"Einsortieren fehlgeschlagen ({error})")


FEATURE = Feature(
    id="eingang",
    name="Eingang",
    kind="werkzeug",
    description="Dateien in StudyHub ziehen: Die KI sortiert sie in Kurs oder „Allgemein“ und eine Kategorie "
                "(Skript, Übung, Altklausur, Lernstrategie …), Unsicheres wartet auf dich.",
    router=router,
    ui=("eingang.js",),
    start=start,
)
