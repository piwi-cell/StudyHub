"""Baustein „Karteikarten“: Lernstapel je Kurs mit SM-2, eigene Karten, Anki und Textdateien (Werkzeug).

Fachlogik in logic.py, Endpunkte /api/cards/* und /api/anki/*, Stapel je Kurs über den Hook overview.
KI-Karten erzeugt der Kern (ai.py, Aufgabe „flashcards“, MCP save_flashcards) und legt sie im KI-Cache ab;
der Baustein führt nur ihren Lernstand. Daten: APP_DIR/cards/karten.json (Version 1);
Version 0 lag in APP_DIR/karten.json.
"""

import re
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

import app_platform
import core
import deps
import integrations
from features.cards import logic
from features.contract import Context, CourseView, Feature, FeatureContext, adopt_legacy

router = APIRouter(dependencies=[deps.api])


class Review(BaseModel):
    id: str
    bewertung: Literal["nochmal", "schwer", "gewusst"]


@router.post("/api/cards/review")
def review(ctx: FeatureContext, body: Review) -> dict:
    """Bewertung einer Karteikarte speichern (SM-2); liefert die Tage bis zur nächsten Wiederholung."""
    try:
        result = logic.review(ctx.data_dir, body.id, body.bewertung)
    except logic.CardError as error:
        raise HTTPException(400, str(error)) from None
    return {"ok": True, "inTagen": result["interval"], "faellig": result["due"]}


@router.delete("/api/cards/{cid}")
def delete(ctx: FeatureContext, cid: str) -> dict:
    """Karte löschen: eigene und importierte ganz, KI-Karten werden ausgeblendet."""
    try:
        kind = logic.delete_card(ctx.data_dir, cid)
    except logic.CardError as error:
        raise HTTPException(400, str(error)) from None
    ctx.log(f"Karte {cid} gelöscht ({kind})")
    return {"ok": True, "art": kind}


class OriginDelete(BaseModel):
    kurs: str
    quelle: str = Field(min_length=1, max_length=500)


@router.post("/api/cards/delete-origin")
def delete_origin(ctx: FeatureContext, body: OriginDelete) -> dict:
    """Alle eigenen Karten eines Kurses aus einer Herkunft löschen (ein Anki-Deck, eine Textdatei)."""
    return {"ok": True, "geloescht": logic.delete_origin(ctx.data_dir, deps.require_course(body.kurs), body.quelle)}


@router.post("/api/cards/import")
def text_import(ctx: FeatureContext, kurs: Annotated[str, Form()], file: Annotated[UploadFile, File()]) -> dict:
    """Karten aus einer Textdatei (Anki: „Notizen als Text“, oder eigene Liste mit Tabulator)."""
    data = file.file.read(5_000_001)
    if len(data) > 5_000_000:
        raise HTTPException(400, "Datei größer als 5 MB")
    try:
        parsed = logic.parse_text(data.decode("utf-8", errors="replace"))
        return logic.add_cards(ctx.data_dir, deps.require_course(kurs), parsed,
                               f"Textdatei · {file.filename or 'Import'}")
    except logic.CardError as error:
        raise HTTPException(400, str(error)) from None


@router.get("/api/cards/export")
def text_export(ctx: FeatureContext, kurs: str) -> Response:
    """Alle Karten eines Kurses als Textdatei für Anki (Datei › Importieren)."""
    text = logic.to_text(logic.all_for_course(ctx.data_dir, deps.require_course(kurs), deps.cached_by_path()))
    name = quote(f"Karten {kurs}.txt")
    return Response(text, media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"})


class CourseRequest(BaseModel):
    kurs: str


@router.post("/api/cards/export")
def text_export_file(ctx: FeatureContext, body: CourseRequest) -> dict:
    """Wie GET, aber als Datei im Download-Ordner (im App-Fenster gibt es keine Browser-Downloads)."""
    found = logic.all_for_course(ctx.data_dir, deps.require_course(body.kurs), deps.cached_by_path())
    if not found:
        raise HTTPException(400, "Dieser Kurs hat noch keine Karteikarten")
    downloads = app_platform.downloads_dir()
    downloads.mkdir(parents=True, exist_ok=True)
    base = re.sub(r"[/:\x00-\x1f]", "-", f"Karten {body.kurs}")[:150]
    path, n = downloads / f"{base}.txt", 2
    while path.exists():
        path, n = downloads / f"{base} ({n}).txt", n + 1
    path.write_text(logic.to_text(found), encoding="utf-8")
    app_platform.reveal(path)
    ctx.log(f"{len(found)} aus {body.kurs} nach {path.name} exportiert")
    return {"ok": True, "datei": path.name, "karten": len(found)}


@router.get("/api/anki/status")
def anki_status() -> dict:
    return integrations.anki_status()


class AnkiImport(BaseModel):
    kurs: str
    deck: str = Field(min_length=1, max_length=300)


@router.post("/api/anki/import")
def anki_import(ctx: FeatureContext, body: AnkiImport) -> dict:
    """Karten eines Anki-Decks über AnkiConnect übernehmen (Lernstand beginnt in StudyHub neu)."""
    kurs = deps.require_course(body.kurs)
    try:
        found = integrations.anki_cards(body.deck)
    except integrations.AnkiError as error:
        raise HTTPException(400, str(error)) from None
    if not found:
        raise HTTPException(400, f"Im Deck „{body.deck}“ sind keine Karten mit Vorder- und Rückseite")
    return logic.add_cards(ctx.data_dir, kurs, [(logic.plain(f), logic.plain(b)) for f, b in found],
                           f"Anki · {body.deck}")


@router.post("/api/anki/export")
def anki_export(ctx: FeatureContext, body: CourseRequest) -> dict:
    """Alle Karten eines Kurses über AnkiConnect nach Anki (Deck „StudyHub::<Kurs>“)."""
    found = logic.all_for_course(ctx.data_dir, deps.require_course(body.kurs), deps.cached_by_path())
    if not found:
        raise HTTPException(400, "Dieser Kurs hat noch keine Karteikarten")
    try:
        result = integrations.anki_export(body.kurs, found)
    except integrations.AnkiError as error:
        raise HTTPException(400, str(error)) from None
    core.log(f"Karten: {result['neu']} aus {body.kurs} nach Anki · {result['deck']} "
             f"({result.get('vorhanden', 0)} schon vorhanden)")
    return result


def migrate(ctx: Context, old: int) -> None:
    if old < 1:
        adopt_legacy(ctx, core.APP_DIR / logic.LEGACY_STORE, logic.STORE_NAME)


def overview(ctx: Context, course: CourseView) -> dict:
    """Stapel des Kurses für /api/studyhub (Karten der sichtbaren Dateien und eigene Karten), dazu Zeile der
    Kurskachel und Chip für „Heute dran“, wenn Karten fällig sind."""
    stack = logic.stack(ctx.data_dir, course.name, course.files, course.ai_entries)
    if due := stack["faellig"]:
        stack["info"] = f"{due} {'Karte' if due == 1 else 'Karten'} fällig"
        wort = "Karteikarte" if due == 1 else "Karteikarten"
        stack["heute"] = [{"text": f"{due} {wort} fällig", "tab": "karteikarten", "icon": "karten",
                           "gewicht": due}]
    return stack


FEATURE = Feature(
    id="cards",
    name="Karteikarten",
    kind="werkzeug",
    description="Karten aus deinen Unterlagen lernen, mit Wiederholung nach Plan (SM-2); Austausch mit Anki.",
    data_version=1,
    router=router,
    existed_before=True,  # Bestandsinstallationen behalten ihn eingeschaltet (features.adopt_installation)
    migrate=migrate,
    on_course_renamed=lambda ctx, old, new: logic.rename_folder(ctx.data_dir, old, new, deps.cached_by_path()),
    overview=overview,
)
