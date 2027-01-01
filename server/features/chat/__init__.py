"""Baustein „Chat mit Claude“: Panel rechts, Fragen zum angesehenen Dokument oder Kurs (Werkzeug).

Im Reader steht dasselbe Gespräch als Tab „Fragen“ neben der Vorlesung und kennt die aufgeschlagene Seite.
Fachlogik in logic.py, Endpunkte /api/chat (GET Verlauf, POST Frage, DELETE Verlauf oder einzelne Frage löschen)
und /api/chat/merken (vorgeschlagene Notiz ins Lernprofil).
Daten: APP_DIR/chat/chat.json (Version 1); Version 0 lag in APP_DIR/KI/chat.json.
"""

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import ai
import claude_cli
import core
import deps
import ki_kontext
from features.chat import logic
from features.contract import Context, Feature, FeatureContext, adopt_legacy

router = APIRouter(dependencies=[deps.api])


class ChatRequest(BaseModel):
    kurs: str
    pfad: str | None = None
    text: str = Field(min_length=1, max_length=4000)
    seite: int | None = Field(default=None, ge=1, le=5000)  # aufgeschlagene Seite, nur mit pfad
    ersetzt: str = Field(default="", max_length=40)  # Kennung der Frage, die geändert und neu gestellt wird
    umfang: Literal["", "seite", "dokument", "kurs"] = ""  # Tab „Fragen“: wie weit die Frage greift, nur mit pfad
    modell: Literal["", "schnell", "gruendlich"] = ""  # Modellwahl des Tabs, wird gemerkt


class NoteRequest(BaseModel):
    kurs: str
    pfad: str | None = None
    id: str = Field(min_length=1, max_length=40)


def _target(kurs: str, pfad: str | None) -> tuple[str, Path | None, str | None]:
    """Kurs und (falls angegeben) Dokument des Chats; das Dokument muss im Kurs liegen."""
    course = deps.require_course(kurs)
    if not pfad:
        return course, None, None
    path = deps.mirror_path(pfad)
    relative = core.nfc(path.relative_to(core.MIRROR_DIR.resolve()).as_posix())
    if relative.split("/", 1)[0] != course:
        raise HTTPException(404, "Datei nicht gefunden")
    return course, path, relative


def _ready(provider: str) -> str:
    """Leer, wenn der Chat antworten kann; sonst der Hinweis für das Panel."""
    if provider != ai.CLAUDE_ABO:
        return ""
    status = claude_cli.status()
    if not status["installed"]:
        return "Claude Code ist nicht installiert (StudyHub-Installer erneut ausführen)."
    return "" if status["logged_in"] else "Erst bei Claude anmelden: Einstellungen › KI › Claude (Abo)."


@router.get("/api/chat")
def history(ctx: FeatureContext, kurs: str, pfad: str | None = None) -> dict:
    course, path, relative = _target(kurs, pfad)
    provider = deps.ai_provider(core.load_config())
    claude = provider in (ai.CLAUDE_ABO, "claude")
    return {"kontext": logic.label(course, relative), "verlauf": logic.history(ctx.data_dir, course, relative),
            "gescannt": logic.scanned(path, relative) if path else False,
            "anmelden": _ready(provider), "modell": logic.choice(ctx.data_dir),
            "modelle": [{"id": k, "name": n, "info": i} for k, (_, n, i) in logic.MODELS.items()] if claude else []}


@router.post("/api/chat")
def ask(ctx: FeatureContext, body: ChatRequest) -> dict:
    """Frage an Claude zum Dokument (pfad) oder zum ganzen Kurs; der Verlauf wird gespeichert."""
    course, path, relative = _target(body.kurs, body.pfad)
    config = core.load_config()
    provider = deps.ai_provider(config)
    files = [(p, core.nfc(p.relative_to(core.MIRROR_DIR).as_posix())) for p in deps.mirror_files()] \
        if not path or body.umfang == "kurs" else []
    if body.modell:
        logic.choose(ctx.data_dir, body.modell)
    try:
        return logic.ask(ctx.data_dir, course, body.text, files, provider, deps.provider_model(config, provider),
                         path, relative, body.seite if path else None, body.ersetzt,
                         body.umfang if path else "", body.modell)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


@router.post("/api/chat/merken")
def remember(ctx: FeatureContext, body: NoteRequest) -> dict:
    """Von Claude vorgeschlagene Notiz ins Lernprofil übernehmen; nur auf Klick der Person."""
    course, _, relative = _target(body.kurs, body.pfad)
    try:
        if not logic.remember(ctx.data_dir, course, relative, body.id):
            raise HTTPException(404, "Diese Notiz gibt es nicht mehr")
    except ki_kontext.ProfileError as error:
        raise HTTPException(400, str(error)) from None
    return {"ok": True}


@router.delete("/api/chat")
def clear(ctx: FeatureContext, kurs: str, pfad: str | None = None, id: str | None = None) -> dict:
    """Ganzen Verlauf löschen, mit `id` nur diese Frage samt Antwort."""
    course, _, relative = _target(kurs, pfad)
    if id is not None:
        if not logic.remove(ctx.data_dir, course, relative, id):
            raise HTTPException(404, "Diese Frage gibt es nicht mehr")
        return {"ok": True}
    logic.clear(ctx.data_dir, course, relative)
    return {"ok": True}


def migrate(ctx: Context, old: int) -> None:
    if old < 1:
        adopt_legacy(ctx, core.APP_DIR / logic.LEGACY_STORE, logic.STORE_NAME)


FEATURE = Feature(
    id="chat",
    name="Chat mit Claude",
    kind="werkzeug",
    description="Fragen zum gerade angesehenen Dokument oder Kurs, Antworten mit Quellen aus deinen Unterlagen.",
    data_version=1,
    router=router,
    ui=("chat.js",),
    existed_before=True,  # Bestandsinstallationen behalten ihn eingeschaltet (features.adopt_installation)
    migrate=migrate,
    on_course_renamed=lambda ctx, old, new: logic.rename_folder(ctx.data_dir, old, new),
)
