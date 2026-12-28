"""Endpunkte der Probeklausur auf Papier oder Tablet (Klausurfenster `ui/studyhub/klausur.html`)."""

import shutil
import tempfile
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

import ai
import app_platform
import core
import deps
import goodnotes
import integrations
from features.contract import FeatureContext
from features.reader import logic, mock_exam, paper, paper_read, paper_result

router = APIRouter(prefix="/api/reader/klausurbogen", dependencies=[deps.api])
ID = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


class Start(BaseModel):
    layout_revision: int | None = Field(default=None, ge=1)
    entwurf_id: str | None = Field(default=None, max_length=40)
    altklausur: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")


class Attempt(BaseModel):
    id: ID


class Clock(Attempt):
    laeuft: bool
    minuten: int | None = Field(default=None, ge=0, le=600)


class Appeal(Attempt):
    aufgabe: int = Field(ge=0, le=200)
    antwort: str | None = Field(default=None, max_length=4000)
    grund: str = Field(default="", max_length=1000)


class Way(Attempt):
    weg: Literal["oeffnen", "tablet", "ordner", "remarkable", "goodnotes", "airdrop", "airdrop-aus"]


class Local(Attempt):
    pfade: list[str] = Field(default_factory=list, max_length=60)  # leer: gefundene Datei


def _attempt(ctx, course: str, attempt_id: str) -> dict:
    attempt = mock_exam.current(ctx.data_dir, course)
    if not attempt or attempt["id"] != attempt_id:
        raise ai.AIError("Diese Probeklausur ist nicht mehr aktuell")
    return attempt


def _state(ctx, course: str) -> dict:
    from features.reader import exam_response  # erst hier: das Paket lädt dieses Modul

    attempt = mock_exam.current(ctx.data_dir, course)
    response = exam_response(attempt)
    if attempt and attempt.get("verdeckt"):  # vor dem Auspacken steht das Ergebnis nirgends in der Antwort
        response["versuch"] = {**response["versuch"], "bewertung": []}
    shown = (attempt or {}).get("papier")
    file = paper.found(ctx.data_dir, attempt) if shown and attempt["bewertung"] is None else None
    target = paper.exchange_folder(ctx.data_dir) if shown else None
    return {**response, "kurs": course, "ergebnis": paper_result.summary(ctx.data_dir, course, attempt),
            "felder": paper.fields(ctx.data_dir, attempt["id"]) if shown else [],
            "arbeitet": bool(attempt) and paper.busy(ctx.data_dir, attempt["id"]),
            "gefunden": {"name": file.name, "ordner": paper.folder_label(file.parent),
                         "zeit": file.stat().st_mtime} if file else None,
            "airdrop": paper.watches_downloads(ctx.data_dir),
            "ordner": paper.folder_label(target) if target else None}


def _ai() -> tuple[str, str | None]:
    config = core.load_config()
    provider = deps.ai_provider(config)
    return provider, logic.model_for(provider, deps.provider_model(config, provider))


def _run(action):
    try:
        return action()
    except (ai.AIError, integrations.ShareError) as error:
        raise HTTPException(400, str(error)) from None


@router.get("")
def state(ctx: FeatureContext, kurs: str) -> dict:
    return _state(ctx, deps.require_course(kurs))


@router.get("/wege")
def ways() -> dict:
    """Wege aufs Tablet, die es auf diesem Mac gibt (eigener Abruf, weil die Suche nach dem reMarkable dauert)."""
    tablet = integrations.remarkable_status()
    return {"remarkable": tablet["usb"] or tablet["app"], "goodnotes": goodnotes.find_app() is not None}


@router.post("/start")
def start(ctx: FeatureContext, kurs: str, body: Start) -> dict:
    course = deps.require_course(kurs)
    _run(lambda: paper.start(ctx.data_dir, course, revision=body.layout_revision, draft_id=body.entwurf_id,
                             exam_id=body.altklausur))
    return _state(ctx, course)


@router.post("/uhr")
def clock(ctx: FeatureContext, kurs: str, body: Clock) -> dict:
    course = deps.require_course(kurs)
    _run(lambda: paper.clock(ctx.data_dir, course, body.id, body.laeuft, body.minuten))
    return _state(ctx, course)


@router.post("/weg")
def hand_out(ctx: FeatureContext, kurs: str, body: Way) -> dict:
    """Bogen öffnen (Drucken in der Vorschau), in den Austauschordner legen oder an ein Tablet schicken."""
    course = deps.require_course(kurs)

    def send() -> str:
        attempt = _attempt(ctx, course, body.id)
        if body.weg == "ordner":
            paper.choose_folder(ctx.data_dir)
            return ""
        if body.weg.startswith("airdrop"):
            paper.watch_downloads(ctx.data_dir, body.weg == "airdrop")
            return ""
        if body.weg == "tablet":
            app_platform.reveal(paper.share(ctx.data_dir, course, attempt))
            return ""
        copy = paper.print_copy(ctx.data_dir, attempt)
        if body.weg == "oeffnen":
            app_platform.open_path(copy)
            return ""
        return integrations.send_remarkable(copy) if body.weg == "remarkable" else integrations.send_goodnotes(copy)

    return {"ueber": _run(send), **_state(ctx, course)}


@router.post("/abgeben")
def hand_in(ctx: FeatureContext, kurs: str, id: ID, files: Annotated[list[UploadFile], File()]) -> dict:
    """Bearbeitete PDF oder Fotos (Ziehen und Ablegen, Dateifeld)."""
    course = deps.require_course(kurs)

    def save() -> dict:
        attempt, paths = _attempt(ctx, course, id), []
        with tempfile.TemporaryDirectory() as tmp:
            for number, upload in enumerate(files):
                name = Path((upload.filename or "").replace("\\", "/")).name or "Abgabe"
                target = Path(tmp) / str(number) / name
                target.parent.mkdir()
                with open(target, "wb") as out:
                    shutil.copyfileobj(upload.file, out)
                paths.append(target)
            return paper.submit(ctx.data_dir, course, attempt, paths)

    _run(save)
    return _state(ctx, course)


@router.post("/abgeben-lokal")
def hand_in_local(ctx: FeatureContext, kurs: str, body: Local) -> dict:
    """Im Dateidialog der App gewählte Dateien oder die gefundene Fassung aus Austauschordner oder „Downloads“."""
    course = deps.require_course(kurs)

    def save() -> dict:
        attempt = _attempt(ctx, course, body.id)
        if body.pfade:
            paths = [Path(p) for p in body.pfade]
        else:
            file = paper.found(ctx.data_dir, attempt)
            paths = [file] if file else []
        if any(not p.is_file() for p in paths):
            raise ai.AIError("Datei nicht gefunden")
        return paper.submit(ctx.data_dir, course, attempt, paths)

    _run(save)
    return _state(ctx, course)


@router.post("/lesen")
def read(ctx: FeatureContext, kurs: str, body: Attempt) -> dict:
    """Handschrift in Text übertragen (KI, dauert bis zu einigen Minuten)."""
    course = deps.require_course(kurs)
    provider, model = _ai()
    _run(lambda: paper_read.read(ctx.data_dir, course, _attempt(ctx, course, body.id), provider, model))
    return _state(ctx, course)


@router.post("/auspacken")
def unwrap(ctx: FeatureContext, kurs: str, body: Attempt) -> dict:
    course = deps.require_course(kurs)
    _run(lambda: mock_exam.reveal(ctx.data_dir, course, body.id))
    return _state(ctx, course)


@router.post("/einspruch")
def appeal(ctx: FeatureContext, kurs: str, body: Appeal) -> dict:
    """Eine Aufgabe neu bewerten lassen: Abschrift berichtigen oder begründen. Geht auch bei getippten Klausuren."""
    course = deps.require_course(kurs)
    provider, model = _ai()
    _run(lambda: mock_exam.appeal(ctx.data_dir, course, body.id, body.aufgabe, body.antwort, body.grund, provider,
                                  model))
    (paper.folder(ctx.data_dir, body.id) / "korrektur.pdf").unlink(missing_ok=True)
    return _state(ctx, course)


@router.delete("")
def discard(ctx: FeatureContext, kurs: str, id: ID) -> dict:
    course = deps.require_course(kurs)
    _run(lambda: paper.discard(ctx.data_dir, course, id))
    return _state(ctx, course)


@router.get("/bogen", response_model=None)
def sheet(ctx: FeatureContext, kurs: str, id: ID) -> FileResponse:
    """Bogen zur Ansicht: HTML, bei Altklausuren die Originalseiten als PDF."""
    _run(lambda: _attempt(ctx, deps.require_course(kurs), id))
    target = paper.folder(ctx.data_dir, id)
    html = target / "bogen.html"
    return FileResponse(html if html.exists() else target / "bogen.pdf")


@router.get("/seite")
def page(ctx: FeatureContext, kurs: str, id: ID, nr: Annotated[int, Field(ge=1, le=paper.MAX_PAGES)]) -> FileResponse:
    _run(lambda: _attempt(ctx, deps.require_course(kurs), id))
    file = paper.folder(ctx.data_dir, id) / "seiten" / f"{nr:02}.jpg"
    if not file.is_file():
        raise HTTPException(404, "Seite nicht gefunden")
    return FileResponse(file)


@router.get("/korrektur")
def correction(ctx: FeatureContext, kurs: str, id: ID, t: str = "") -> HTMLResponse:
    """Korrigierte Klausur zur Ansicht. Die Bildadressen tragen den Token dieser Anfrage weiter."""
    course = deps.require_course(kurs)

    def build() -> str:
        attempt = _attempt(ctx, course, id)
        paper_result.require_open(attempt)
        return paper_result.correction_html(
            ctx.data_dir, course, attempt, lambda n: f"seite?{urlencode({'kurs': course, 'id': id, 'nr': n, 't': t})}")

    return HTMLResponse(_run(build))


@router.post("/korrektur")
def open_correction(ctx: FeatureContext, kurs: str, body: Attempt) -> dict:
    """Korrigierte Klausur als PDF öffnen (dort sichern oder drucken)."""
    course = deps.require_course(kurs)
    app_platform.open_path(_run(lambda: paper_result.correction_pdf(
        ctx.data_dir, course, _attempt(ctx, course, body.id))))
    return {"ok": True}

