"""Baustein „Reader“: Dokument im App-Fenster (Vollbild) mit Seitenleiste „Teste mich zu Seite N“ (Werkzeug).

Die Anzeige selbst übernimmt die Oberfläche (PDF aus /api/file im Rahmen). Der Server liefert Fragen zu einer Seite
und bewertet Antworten (logic.py). Er speichert nichts, daher kein Datenformat zu migrieren.
Endpunkte: GET /api/reader/seiten, POST /api/reader/fragen, POST /api/reader/bewerten.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

import ai
import core
import deps
from features.contract import Feature
from features.reader import logic

router = APIRouter(dependencies=[deps.api])


class QuestionsRequest(BaseModel):
    pfad: str
    seite: int = Field(ge=1, le=5000)
    anzahl: int = Field(default=4, ge=1, le=8)


class GradeRequest(BaseModel):
    pfad: str
    seite: int = Field(ge=1, le=5000)
    fragen: list[str] = Field(min_length=1, max_length=8)
    antworten: list[str] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def same_length(self):
        if len(self.fragen) != len(self.antworten):
            raise ValueError("Zu jeder Frage gehört eine Antwort")
        if any(len(q) > 1000 for q in self.fragen) or any(len(a) > 4000 for a in self.antworten):
            raise ValueError("Frage oder Antwort zu lang")
        return self


def _target(pfad: str):
    path = deps.mirror_path(pfad)
    relative = core.nfc(path.relative_to(core.MIRROR_DIR.resolve()).as_posix())
    deps.require_course(relative.split("/", 1)[0])
    return path, relative


@router.get("/api/reader/seiten")
def pages(pfad: str) -> dict:
    """Seitenzahl des Dokuments, damit das Blättern am Ende stehen bleibt; null, wenn sie nicht lesbar ist."""
    path, _ = _target(pfad)
    return {"seiten": logic.page_count(path)}


@router.post("/api/reader/fragen")
def questions(body: QuestionsRequest) -> dict:
    """Fragen zu den Seiten bis `seite` des Dokuments."""
    path, relative = _target(body.pfad)
    config = core.load_config()
    provider = deps.ai_provider(config)
    try:
        model = logic.model_for(provider, deps.provider_model(config, provider))
        return logic.questions(path, relative, body.seite, body.anzahl, provider, model)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


@router.post("/api/reader/bewerten")
def grade(body: GradeRequest) -> dict:
    """Bewertet Antworten zu den Fragen aus /api/reader/fragen."""
    path, relative = _target(body.pfad)
    config = core.load_config()
    provider = deps.ai_provider(config)
    try:
        model = logic.model_for(provider, deps.provider_model(config, provider))
        return logic.grade(path, relative, body.seite, body.fragen, body.antworten, provider, model)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


FEATURE = Feature(
    id="reader",
    name="Reader",
    kind="werkzeug",
    description="Dokumente im Vollbild lesen, mit Fragen zur aktuellen Seite („Teste mich“) und Bewertung.",
    data_version=1,
    router=router,
    ui=("reader.js",),
)
