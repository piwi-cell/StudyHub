"""Baustein „Lernseiten“: frei gestaltete Lerninhalte je Kurs, als eigene Tabs (Werkzeug).

Ersetzt den früheren Plus-Knopf mit festem Katalog (Formelsammlung, Mindmap, Glossar, Übungsaufgaben). Seiten
entstehen auf zwei Wegen: Claude Desktop legt sie über MCP an (save_learning_page in server/mcp_server.py), oder
die Person beschreibt in StudyHub in einem Satz, was sie braucht, und die eingestellte KI baut die Seite aus
allen Unterlagen des Kurses (POST /api/lernseiten/erstellen). Aufgaben lassen sich als „gekonnt“ oder „nochmal“
markieren; offene erscheinen unter „Heute dran“.
Fachlogik in logic.py. Daten: APP_DIR/lernseiten/seiten.json (Version 1); Version 0 = APP_DIR/KI/kurs-skills.json.
"""

import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import ai
import core
import deps
import markdown_docs
from features.contract import Context, CourseView, Feature, FeatureContext
from features.lernseiten import logic

router = APIRouter(dependencies=[deps.api])
MAX_CHARS = 600_000  # ca. 150k Tokens Kursmaterial pro Anfrage; längere Kurse werden gleichmäßig gekürzt

SYSTEM = (
    "Du bist ein Lernassistent für Studierende der Universität Mannheim und baust Lernseiten für die App StudyHub. "
    "Du bekommst alle Unterlagen eines Kurses als Markdown (<dokument pfad=…>, Seiten als „## Seite n“) und einen "
    "Wunsch der Person. Arbeite nur mit diesem Material; erfinde nichts. Antworte auf Deutsch, Fachbegriffe aus "
    "englischen Unterlagen bleiben englisch. Gib bei jedem Block die Quelle als „Dateiname, S. n“ an. "
    "Eine Lernseite besteht aus Blöcken; jeder Block hat alle Felder, nicht benötigte bleiben leer (\"\" bzw. []). "
    "Blocktypen:\n" + logic.block_guide() + "\n"
    "Wähle Aufbau und Blocktypen so, wie es dem Wunsch am besten dient, und halte die Seite fokussiert."
)


class CreateRequest(BaseModel):
    kurs: str
    wunsch: str = Field(min_length=3, max_length=1000)


class RenameRequest(BaseModel):
    kurs: str
    titel: str = Field(min_length=1, max_length=120)


class StateRequest(BaseModel):
    kurs: str
    block: str
    stand: str | None = None


def _error(error: logic.PageError) -> HTTPException:
    return HTTPException(404 if "nicht gefunden" in str(error) else 400, str(error))


@router.post("/api/lernseiten/erstellen")
def create(ctx: FeatureContext, body: CreateRequest) -> dict:
    """Neue Lernseite nach einem freien Wunsch, mit der eingestellten KI aus allen Unterlagen des Kurses."""
    course = deps.require_course(body.kurs)
    config = core.load_config()
    provider = deps.ai_provider(config)
    files = [(p, core.nfc(p.relative_to(core.MIRROR_DIR).as_posix())) for p in deps.mirror_files()]
    material, sources = markdown_docs.course_markdown(course, files, MAX_CHARS)
    if not material:
        raise HTTPException(400, "Noch keine lesbaren Dokumente in diesem Kurs (gescannte PDFs erst einmal mit "
                            "Claude zusammenfassen, dann gibt es ihre Markdown-Fassung)")
    prompt = f"<kurs name=\"{course}\">\n{material}\n</kurs>\n\n<wunsch>\n{body.wunsch.strip()}\n</wunsch>"
    started = time.monotonic()
    try:
        output = ai.complete(provider, SYSTEM, prompt, logic.SCHEMA, deps.provider_model(config, provider))
        page = logic.save_page(ctx.data_dir, course, output, "studyhub", overwrite=False)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None
    except logic.PageError as error:
        if "schon die Lernseite" not in str(error):
            raise _error(error) from None
        taken, n = {p["titel"].casefold() for p in logic.pages(ctx.data_dir, course)}, 2
        while f"{output['titel'][:110]} {n}".casefold() in taken:
            n += 1
        output["titel"] = f"{output['titel'][:110]} {n}"  # nie still überschreiben
        page = logic.save_page(ctx.data_dir, course, output, "studyhub")
    ctx.log(f"„{page['titel']}“ für {course} erstellt ({len(sources)} Dokumente, {provider}, "
            f"{time.monotonic() - started:.0f} s)")
    return {"id": page["id"], "titel": logic.escaped(page["titel"])}


@router.patch("/api/lernseiten/{seite}")
def rename(ctx: FeatureContext, seite: str, body: RenameRequest) -> dict:
    try:
        page = logic.rename_page(ctx.data_dir, deps.require_course(body.kurs), seite, body.titel)
    except logic.PageError as error:
        raise _error(error) from None
    return {"id": page["id"], "titel": logic.escaped(page["titel"])}


@router.delete("/api/lernseiten/{seite}")
def delete(ctx: FeatureContext, seite: str, kurs: str) -> dict:
    course = deps.require_course(kurs)
    try:
        page = logic.delete_page(ctx.data_dir, course, seite)
    except logic.PageError as error:
        raise _error(error) from None
    ctx.log(f"„{page['titel']}“ in {course} gelöscht")
    return {"ok": True}


@router.post("/api/lernseiten/{seite}/stand")
def state(ctx: FeatureContext, seite: str, body: StateRequest) -> dict:
    """Lernstand einer Aufgabe setzen („gekonnt“, „nochmal“) oder mit null zurücksetzen."""
    try:
        block = logic.set_state(ctx.data_dir, deps.require_course(body.kurs), seite, body.block, body.stand)
    except logic.PageError as error:
        raise _error(error) from None
    return {"block": block["id"], "stand": block.get("stand")}


def overview(ctx: Context, course: CourseView) -> dict:
    """Seiten des Kurses (HTML-maskiert) für die Tabs; Chip „Heute dran“ für die Seite mit den meisten offenen
    Aufgaben."""
    pages = logic.pages(ctx.data_dir, course.name)
    result: dict = {"seiten": logic.escaped(pages)}
    if pages:
        result["info"] = f"{len(pages)} Lernseite{'n' if len(pages) != 1 else ''}"
        busiest = max(pages, key=logic.open_tasks)
        if n := logic.open_tasks(busiest):
            result["heute"] = [{"text": logic.escaped(f"{n} Aufgabe{'n' if n != 1 else ''} offen · {busiest['titel']}"),
                                "tab": f"seite-{busiest['id']}", "icon": "lernplan", "gewicht": n}]
    return result


def migrate(ctx: Context, old: int) -> None:
    if old < 1:
        if count := logic.adopt_legacy_skills(ctx.data_dir, core.APP_DIR / logic.LEGACY_SKILLS):
            ctx.log(f"{count} frühere Kurs-Skills als Lernseiten übernommen")


FEATURE = Feature(
    id="lernseiten",
    name="Lernseiten",
    kind="werkzeug",
    description="Eigene Lernseiten je Kurs (Formeln, Begriffe, Aufgaben, Mindmaps …), von Claude angelegt oder "
                "in StudyHub mit einem Satz gewünscht.",
    data_version=1,
    router=router,
    ui=("lernseiten.js",),
    existed_before=True,  # Nachfolger der Kurs-Skills: Bestandsinstallationen behalten ihn eingeschaltet
    migrate=migrate,
    on_course_renamed=lambda ctx, old, new: logic.rename_folder(ctx.data_dir, old, new),
    overview=overview,
)
