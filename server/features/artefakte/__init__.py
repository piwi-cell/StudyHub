"""Baustein „Artefakte & Links“: eigene Claude-Artefakte und andere Lernseiten je Kurs, als Knöpfe (Werkzeug).

Gespeichert wird nur der Verweis; ein Klick öffnet die Seite im Standardbrowser (app_platform.open_url). So
bleiben Lernstand und KI-Funktionen eines Artefakts in claude.ai, und StudyHub ist der eine Ort, an dem man
alles findet. Einträge legt die Person im Tab „+“ an oder Claude Desktop über MCP (add_course_link in
server/mcp_server.py). Fachlogik in logic.py. Daten: APP_DIR/artefakte/links.json (Version 1).
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import app_platform
import deps
from features.artefakte import logic
from features.contract import Context, CourseView, Feature, FeatureContext

router = APIRouter(dependencies=[deps.api])


class AddRequest(BaseModel):
    kurs: str
    titel: str = Field(min_length=1, max_length=logic.MAX_TITLE)
    url: str = Field(min_length=8, max_length=logic.MAX_URL)
    notiz: str = Field("", max_length=logic.MAX_NOTE)


class UpdateRequest(BaseModel):
    kurs: str
    titel: str | None = Field(None, min_length=1, max_length=logic.MAX_TITLE)
    notiz: str | None = Field(None, max_length=logic.MAX_NOTE)


class CourseRequest(BaseModel):
    kurs: str


def _error(error: logic.LinkError) -> HTTPException:
    return HTTPException(404 if "nicht gefunden" in str(error) else 400, str(error))


@router.post("/api/artefakte")
def add(ctx: FeatureContext, body: AddRequest) -> dict:
    course = deps.require_course(body.kurs)
    try:
        entry = logic.add_link(ctx.data_dir, course, body.titel, body.url, body.notiz)
    except logic.LinkError as error:
        raise _error(error) from None
    ctx.log(f"„{entry['titel']}“ zu {course} hinzugefügt")
    return logic.escaped([entry])[0]


@router.patch("/api/artefakte/{eintrag}")
def update(ctx: FeatureContext, eintrag: str, body: UpdateRequest) -> dict:
    try:
        entry = logic.update_link(ctx.data_dir, body.kurs, eintrag, body.titel, body.notiz)
    except logic.LinkError as error:
        raise _error(error) from None
    return logic.escaped([entry])[0]


@router.delete("/api/artefakte/{eintrag}")
def delete(ctx: FeatureContext, eintrag: str, kurs: str) -> dict:
    try:
        entry = logic.delete_link(ctx.data_dir, kurs, eintrag)
    except logic.LinkError as error:
        raise _error(error) from None
    ctx.log(f"„{entry['titel']}“ aus {kurs} entfernt")
    return {"ok": True}


@router.post("/api/artefakte/{eintrag}/oeffnen")
def open_link(ctx: FeatureContext, eintrag: str, body: CourseRequest) -> dict:
    """Öffnet die gespeicherte Adresse im Standardbrowser (nie eine Adresse aus der Anfrage)."""
    try:
        entry = logic.get_link(ctx.data_dir, body.kurs, eintrag)
    except logic.LinkError as error:
        raise _error(error) from None
    app_platform.open_url(logic.clean_url(entry["url"]))
    return {"ok": True}


def overview(ctx: Context, course: CourseView) -> dict:
    entries = logic.links(ctx.data_dir, course.name)
    result: dict = {"links": logic.escaped(entries)}
    if entries:
        art = sum(e["art"] == "artefakt" for e in entries)
        parts = [f"{art} Artefakt{'e' if art != 1 else ''}" if art else "",
                 f"{len(entries) - art} Link{'s' if len(entries) - art != 1 else ''}" if len(entries) - art else ""]
        result["info"] = " · ".join(p for p in parts if p)
    return result


FEATURE = Feature(
    id="artefakte",
    name="Artefakte & Links",
    kind="werkzeug",
    description="Eigene Claude-Artefakte und andere Lernseiten je Kurs als Knöpfe; ein Klick öffnet sie im Browser.",
    data_version=1,
    router=router,
    ui=("artefakte.js",),
    on_course_renamed=lambda ctx, old, new: logic.rename_course(ctx.data_dir, old, new),
    overview=overview,
)
