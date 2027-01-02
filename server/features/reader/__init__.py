"""Baustein „Reader“: Dokument im App-Fenster (Vollbild) mit Seitenleiste „Teste mich“ (Werkzeug).

Die Anzeige selbst übernimmt die Oberfläche (PDF aus /api/file im Rahmen). Der Server stellt Fragen zu einer Seite oder
wählt eine Altklausuraufgabe, bewertet Antworten (logic.py) und merkt sich jede Runde je Dokument in
`APP_DIR/reader/verlauf.json`: GET /api/reader/verlauf, POST /api/reader/fragen und /altklausur, PATCH /runde
(Entwurf der Antworten), POST /api/reader/bewerten, DELETE /api/reader/runde (wegklicken). Rückfragen zu einer
Bewertung: POST und DELETE /api/reader/nachfrage. Fehlerliste: Falsches und Teilrichtiges kommt nach der Bewertung
hinein (fehler.json), POST /api/reader/wiederholen stellt offene Fehler neu, DELETE /api/reader/fehler entfernt einen
Eintrag. Claude liest die Liste über MCP (read_study_mistakes).
"""

import time
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

import ai
import app_platform
import core
import deps
import page_context
from features.contract import Context, CourseView, Feature, FeatureContext
from features.reader import (
    claude_link,
    exam_layout,
    importer,
    learning,
    lernplan_link,
    lernstand,
    logic,
    mock_exam,
    paper_api,
    paper_result,
    past_exams,
    profiles,
    radar,
    sessions,
    shared_pool,
    solution_check,
    task_pool,
)

router = APIRouter(dependencies=[deps.api])
lernplan_link.register()  # Schrittarten und Belege für den Lernplan (server/lernplan.py)
lernstand.register()  # nimmt Fragen aus anderen Bausteinen an (server/lernfragen.py)


class QuestionsRequest(BaseModel):
    pfad: str
    seite: int = Field(ge=1, le=5000)
    anzahl: int = Field(default=4, ge=1, le=8)
    schwerpunkt: str = Field(default="", max_length=500)


class ExamRequest(BaseModel):
    pfad: str
    seite: int = Field(ge=1, le=5000)
    schwerpunkt: str = Field(default="", max_length=500)


class DocumentRequest(BaseModel):
    pfad: str
    ids: list[str] | None = Field(default=None, max_length=20)  # nur diese Fehler wiederholen (Seite „Meine Fehler“)


class TalkItem(BaseModel):
    frage: str = Field(max_length=4000)
    antwort: str = Field(max_length=20_000)
    seite: int | None = Field(default=None, ge=1, le=5000)
    eingetragen: bool = False  # steht schon im Lernstand


class ClaudeRequest(BaseModel):
    pfad: str
    seite: int | None = Field(default=None, ge=1, le=5000)
    fehler_id: str | None = Field(default=None, max_length=40)
    gespraech: list[TalkItem] = Field(default_factory=list, max_length=20)  # letzte Fragen aus dem Tab „Fragen“


class AnswersRequest(BaseModel):
    pfad: str
    runde: str
    antworten: list[str] = Field(max_length=8)
    # freiwillig, je Antwort: Wie sicher war sich die Person? Leer = keine Angabe
    sicherheit: list[Literal["", "sicher", "unsicher", "geraten"]] = Field(default_factory=list, max_length=8)


class FollowUpRequest(BaseModel):
    pfad: str
    runde: str
    nr: int = Field(ge=0, le=7)  # Aufgabe in der Runde, ab 0
    text: str = Field(min_length=1, max_length=2000)
    ganz: bool = False  # ganzes Dokument statt Seite und Umgebung
    tiefe: str = Field(default="", pattern="^(|schnell|gruendlich)$")


def _target(pfad: str):
    path = deps.mirror_path(pfad)
    relative = core.nfc(path.relative_to(core.MIRROR_DIR.resolve()).as_posix())
    deps.require_course(relative.split("/", 1)[0])
    return path, relative


def _ai() -> tuple[str, str | None]:
    config = core.load_config()
    provider = deps.ai_provider(config)
    return provider, logic.model_for(provider, deps.provider_model(config, provider))


def _answer(ctx: Context, relative: str, entry: dict | None = None) -> dict:
    done = logic.rounds(ctx.data_dir, relative)
    course = relative.split("/", 1)[0]
    assigned = lernstand.assigned(ctx.data_dir, course)  # das Thema steht nur im Lernstand, dort wird es korrigiert
    for rated in (r for item in done if item.get("bewertung") for r in item["bewertung"]["bewertung"]):
        rated.update(assigned.get(rated.get("ereignis"), {}))
    listed = logic.mistakes(ctx.data_dir, relative)
    return {"runden": done, "fehler": listed, "stand": logic.stats(done, sum(1 for e in listed if not e["erledigt"])),
            "themen": lernstand.known_topics(ctx.data_dir, course), **({"runde": entry} if entry else {})}


@router.get("/api/reader/verlauf")
def history(ctx: FeatureContext, pfad: str) -> dict:
    """Alle Runden des Dokuments, Stand für die Statusleiste, zuletzt benutzte Seite und Seitenzahl (damit das Blättern
    am Ende stehen bleibt; null, wenn sie nicht lesbar ist)."""
    path, relative = _target(pfad)
    return {**_answer(ctx, relative), "tiefe": deps.chat_depth(),
            "modellwahl": page_context.is_claude(deps.ai_provider(core.load_config())),
            "zuletzt": logic.last_page(ctx.data_dir, relative),
            "seiten": logic.page_count(path), "gescannt": logic.scanned(path, relative)}


@router.post("/api/reader/fragen")
def questions(ctx: FeatureContext, body: QuestionsRequest) -> dict:
    """Fragen zu den Seiten bis `seite`; die Runde wird gespeichert."""
    path, relative = _target(body.pfad)
    provider, model = _ai()
    try:
        result = logic.questions(path, relative, body.seite, body.anzahl, provider, model, body.schwerpunkt)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None
    entry = logic.add_round(ctx.data_dir, relative, "fragen", body.seite, body.schwerpunkt, result["fragen"])
    return _answer(ctx, relative, entry)


@router.post("/api/reader/altklausur")
def exam(ctx: FeatureContext, body: ExamRequest) -> dict:
    """Eine Altklausuraufgabe zum Stoff bis `seite`; die Runde wird gespeichert."""
    path, relative = _target(body.pfad)
    provider, model = _ai()
    try:
        result = logic.exam_task(path, relative, body.seite, deps.mirror_files(), provider, model, body.schwerpunkt)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None
    entry = logic.add_round(ctx.data_dir, relative, "altklausur", body.seite, body.schwerpunkt, result["fragen"])
    return _answer(ctx, relative, entry)


@router.post("/api/reader/uebung")
def exercise(ctx: FeatureContext, body: ExamRequest) -> dict:
    """Eine passende Originalübung zum aktuellen Stoff speichern."""
    path, relative = _target(body.pfad)
    try:
        task = logic.exercise_task(path, relative, body.seite, deps.mirror_files(), body.schwerpunkt)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None
    entry = logic.add_round(ctx.data_dir, relative, "uebung", body.seite, body.schwerpunkt, [task])
    return _answer(ctx, relative, entry)


@router.patch("/api/reader/runde")
def draft(ctx: FeatureContext, body: AnswersRequest) -> dict:
    """Entwurf der Antworten sichern (sie bleiben nach Schließen und Neustart stehen)."""
    _, relative = _target(body.pfad)
    logic.save_answers(ctx.data_dir, relative, body.runde, body.antworten, body.sicherheit)
    return {"ok": True}


@router.post("/api/reader/bewerten")
def grade(ctx: FeatureContext, body: AnswersRequest) -> dict:
    """Bewertet die Antworten einer gespeicherten Runde."""
    path, relative = _target(body.pfad)
    provider, model = _ai()
    try:
        entry = logic.get_round(ctx.data_dir, relative, body.runde)
        if entry.get("bewertung"):
            raise ai.AIError("Diese Runde ist schon bewertet")
        answers = [str(a)[:4000] for a in body.antworten][:len(entry["fragen"])]
        answers += [""] * (len(entry["fragen"]) - len(answers))
        result = logic.grade(path, relative, entry["seite"], [f["frage"] for f in entry["fragen"]], answers,
                             provider, model, lernstand.known_topics(ctx.data_dir, relative.split("/", 1)[0]))
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None
    sure = [*body.sicherheit, *[""] * len(answers)]
    logic.record_mistakes(ctx.data_dir, relative, entry["fragen"], result["bewertung"], answers)
    idents = lernstand.record_results(ctx.data_dir, relative.split("/", 1)[0], [
        {**{key: r.get(key) for key in ("urteil", "thema", "fehler", "fehlerart")}, "frage": f["frage"],
         "sicherheit": s, "vermutet": True, "herkunft": "app"}
        for f, r, s in zip(entry["fragen"], result["bewertung"], sure, strict=False)])
    for rated, ident in zip(result["bewertung"], idents, strict=True):
        rated["ereignis"] = ident  # darunter lässt sich das Thema direkt an der Bewertung ändern
    logic.save_grade(ctx.data_dir, relative, body.runde, answers, result, sure[:len(answers)])
    return _answer(ctx, relative, logic.get_round(ctx.data_dir, relative, body.runde))


@router.post("/api/reader/nachfrage")
def follow_up(ctx: FeatureContext, body: FollowUpRequest) -> dict:
    """Rückfrage zur Bewertung einer Aufgabe (Mini-Chat unter dem Urteil)."""
    path, relative = _target(body.pfad)
    config = core.load_config()
    provider = deps.ai_provider(config)
    model = page_context.model_for(provider, deps.provider_model(config, provider), deps.chat_depth(body.tiefe))
    try:
        rated = (logic.get_round(ctx.data_dir, relative, body.runde).get("bewertung") or {}).get("bewertung", [])
        ident = rated[body.nr].get("ereignis") if body.nr < len(rated) else None
        topic = lernstand.assigned(ctx.data_dir, relative.split("/", 1)[0]).get(ident, {}).get("thema", "")
        thread = logic.follow_up(ctx.data_dir, path, relative, body.runde, body.nr, body.text, provider, model,
                                 body.ganz, topic)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None
    return {"nachfragen": thread}


@router.delete("/api/reader/nachfrage")
def delete_follow_up(ctx: FeatureContext, pfad: str, runde: str, nr: Annotated[int, Query(ge=0, le=7)],
                     id: str) -> dict:
    """Eine Rückfrage samt Antwort löschen."""
    _, relative = _target(pfad)
    return {"nachfragen": logic.delete_follow_up(ctx.data_dir, relative, runde, nr, id)}


@router.post("/api/reader/wiederholen")
def repeat(ctx: FeatureContext, body: DocumentRequest) -> dict:
    """Wiederholungsrunde aus den offenen Fehlern des Dokuments (ohne KI-Aufruf)."""
    _, relative = _target(body.pfad)
    try:
        entry = logic.repeat_round(ctx.data_dir, relative, body.ids)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None
    return _answer(ctx, relative, entry)


@router.get("/api/reader/fehler")
def all_mistakes(ctx: FeatureContext) -> dict:
    """Seite „Meine Fehler“: die Fehlerliste aller Kurse, offene zuerst."""
    return logic.overview(ctx.data_dir)


@router.get("/api/reader/lernstand")
def learning_state(ctx: FeatureContext, kurs: str | None = None) -> dict:
    """Gemeinsamer Lernstand: ein Kurs (kurs=…) oder alle Kurse mit Daten. Belegt (bewertet) getrennt von gefragt."""
    names = [deps.require_course(kurs)] if kurs else lernstand.courses(ctx.data_dir)
    return {"kurse": [lernstand.state(ctx.data_dir, name) for name in names]}


class TopicAssignment(BaseModel):
    kurs: str
    id: str = Field(max_length=40)  # aus „zuordnen“ der Lernstand-Antwort
    thema: str = Field(default="", max_length=80)


@router.patch("/api/reader/lernstand")
def correct_learning_state(ctx: FeatureContext, body: TopicAssignment) -> dict:
    """Vermutete Themenzuordnung korrigieren (leeres Thema = „ohne Zuordnung“)."""
    try:
        return lernstand.correct(ctx.data_dir, deps.require_course(body.kurs), body.id, body.thema)
    except KeyError:
        raise HTTPException(404, "Eintrag nicht gefunden") from None


class KnownTopic(BaseModel):
    kurs: str
    thema: str = Field(max_length=80)
    verwerfen: bool = False  # „Nicht nötig“: Vorschlag streichen statt vorrücken


@router.post("/api/reader/lernstand/gekonnt")
def topic_known(ctx: FeatureContext, body: KnownTopic) -> dict:
    """„Kann ich schon“ rückt das vorgeschlagene Auffrischen vor (1, 3, 7, 21 Tage), „Nicht nötig“ streicht es."""
    try:
        return lernstand.mark_known(ctx.data_dir, deps.require_course(body.kurs), body.thema, body.verwerfen)
    except KeyError:
        raise HTTPException(404, "Nichts zum Auffrischen") from None


@router.post("/api/reader/claude")
def discuss_with_claude(ctx: FeatureContext, body: ClaudeRequest) -> dict:
    """Öffnet Claude Desktop mit einem neuen Chat (Kurs, Dokument, Seite, optional ein Fehler im Eingabefeld).
    Antwort: der Auftragstext, falls der Link nicht öffnet (die Oberfläche kopiert ihn dann)."""
    _, relative = _target(body.pfad)
    course = relative.split("/", 1)[0]
    mistake = next((e for e in logic.mistakes(ctx.data_dir, relative) if e["id"] == body.fehler_id), None)
    text = claude_link.prompt(course, relative, body.seite or (mistake or {}).get("seite"), mistake,
                              [item.model_dump() for item in body.gespraech])
    app_platform.open_url(claude_link.url(text))
    return {"ok": True, "text": text}


@router.delete("/api/reader/fehler")
def delete_mistake(ctx: FeatureContext, pfad: str, id: str) -> dict:
    """Eintrag aus der Fehlerliste entfernen."""
    _, relative = _target(pfad)
    logic.delete_mistake(ctx.data_dir, relative, id)
    return _answer(ctx, relative)


@router.delete("/api/reader/runde")
def discard(ctx: FeatureContext, pfad: str, runde: str) -> dict:
    """Runde wegklicken (z. B. aus Versehen gestartet)."""
    _, relative = _target(pfad)
    logic.discard(ctx.data_dir, relative, runde)
    return _answer(ctx, relative)


class MockExamStart(BaseModel):
    minuten: int | None = Field(default=None, ge=5, le=60)
    layout_revision: int | None = Field(default=None, ge=1)
    modus: Literal["klausur", "sofort"] = "klausur"

    entwurf_id: str | None = Field(default=None, max_length=40)


class MockExamAnswers(BaseModel):
    geraten: list[Annotated[int, Field(ge=0)]] | None = Field(default=None, max_length=exam_layout.MAX_TASKS)
    id: str
    antworten: list[Annotated[str, Field(max_length=4000)]] = Field(max_length=exam_layout.MAX_TASKS)


@router.get("/api/reader/fundstellen")
def references(kurs: str, thema: str) -> dict:
    return {"treffer": radar.find(deps.require_course(kurs), thema)}


@router.get("/api/reader/probeklausur")
def get_mock_exam(ctx: FeatureContext, kurs: str) -> dict:
    course = deps.require_course(kurs)
    attempt = mock_exam.current(ctx.data_dir, course)
    template = exam_layout.public(ctx.data_dir, course)
    archive = radar.overview(ctx.data_dir, course)
    return {
        **exam_response(attempt),
        "vorlage": {**template, "profil": profiles.label(course), "papier": profiles.sheet(course).papier},
        "radar": archive,
        "training": sessions.overview(ctx.data_dir, course, archive),
        "altklausuren": past_exams.listing(ctx.data_dir, course),
        "ergebnis": paper_result.summary(ctx.data_dir, course, attempt),
        "kacheln": mock_exam.overview(ctx.data_dir, course, template["entwuerfe"], attempt),
    }


@router.post("/api/reader/probeklausur")
def start_mock_exam(ctx: FeatureContext, kurs: str, body: MockExamStart) -> dict:
    course = deps.require_course(kurs)
    try:
        template = exam_layout.get(ctx.data_dir, course)
        if body.layout_revision is not None:
            attempt = mock_exam.start_from_layout(
                ctx.data_dir, course, template, body.layout_revision, body.entwurf_id, mode=body.modus,
            )
        elif body.minuten is not None and not template["layout"]:
            # Ältere API-Clients setzen die Dauer ausdrücklich; der native Tab verwendet immer ein Layout.
            attempt = mock_exam.start(ctx.data_dir, course, body.minuten, deps.mirror_files())
        else:
            raise ai.AIError("Ein belegtes Klausurlayout und ein passender Entwurf sind erforderlich")
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None
    return exam_response(attempt)


@router.patch("/api/reader/probeklausur")
def save_mock_exam(ctx: FeatureContext, kurs: str, body: MockExamAnswers) -> dict:
    course = deps.require_course(kurs)
    try:
        attempt = mock_exam.save_answers(ctx.data_dir, course, body.id, body.antworten, guesses=body.geraten)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None
    return exam_response(attempt)


class MockExamFeedback(BaseModel):
    id: str
    aufgabe: int = Field(ge=0, lt=exam_layout.MAX_TASKS)
    antwort: str = Field(max_length=4000)


@router.post("/api/reader/probeklausur/feedback")
def check_mock_exam_answer(ctx: FeatureContext, kurs: str, body: MockExamFeedback) -> dict:
    course = deps.require_course(kurs)
    provider, model = _ai()
    try:
        attempt = mock_exam.feedback(ctx.data_dir, course, body.id, body.aufgabe, body.antwort, provider, model)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None
    return exam_response(attempt)


@router.post("/api/reader/probeklausur/auswerten")
def evaluate_mock_exam(ctx: FeatureContext, kurs: str, body: MockExamAnswers) -> dict:
    course = deps.require_course(kurs)
    provider, model = _ai()
    try:
        mock_exam.save_answers(ctx.data_dir, course, body.id, body.antworten, guesses=body.geraten, submit=True)
        attempt = mock_exam.evaluate(ctx.data_dir, course, body.id, provider, model)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None
    return exam_response(attempt)


SECRET = {"richtig", "loesung", "loesungsquelle", "punkteschema", "rechnungen", "pruefungen"}


def _open_task(task: dict) -> dict:
    """Aufgabe ohne alles, was die Lösung verrät. Von einer Zahlenantwort bleibt nur die Einheit."""
    shown = {key: value for key, value in task.items() if key not in SECRET}
    if "zahl" in shown:
        shown["zahl"] = {"einheit": shown["zahl"].get("einheit")}
    return shown


def exam_response(attempt: dict | None) -> dict:
    if attempt:
        attempt = {**attempt, "aufgaben": [_open_task(task) for task in attempt["aufgaben"]]}
    return {"versuch": attempt, "serverzeit": time.time()}


@router.get("/api/reader/klausurlayout")
def get_exam_layout(ctx: FeatureContext, kurs: str) -> dict:
    return exam_layout.public(ctx.data_dir, deps.require_course(kurs))


@router.put("/api/reader/klausurlayout")
def save_exam_layout(ctx: FeatureContext, kurs: str, body: exam_layout.LayoutUpdate) -> dict:
    course = deps.require_course(kurs)
    try:
        return exam_layout.save(ctx.data_dir, course, body, deps.mirror_files())
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


@router.put("/api/reader/klausurentwurf")
def save_exam_draft(ctx: FeatureContext, kurs: str, body: exam_layout.Draft) -> dict:
    course = deps.require_course(kurs)
    try:
        return exam_layout.save_draft(ctx.data_dir, course, body)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


@router.post("/api/reader/klausurentwurf/pruefen")
def check_exam_draft(ctx: FeatureContext, kurs: str, id: str) -> dict:
    """Unabhängige Zweitlösung durch die KI und Abgleich mit der Musterlösung (dauert bis zu einigen Minuten)."""
    course = deps.require_course(kurs)
    provider, model = _ai()
    try:
        return solution_check.run(ctx.data_dir, course, id, provider, model)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


class DraftTitle(BaseModel):
    titel: str = Field(min_length=1, max_length=80)


@router.patch("/api/reader/klausurentwurf")
def rename_exam_draft(ctx: FeatureContext, kurs: str, id: str, body: DraftTitle) -> dict:
    course = deps.require_course(kurs)
    try:
        return exam_layout.edit_draft(ctx.data_dir, course, id, title=body.titel.strip() or None)
    except ai.AIError as error:
        raise HTTPException(404, str(error)) from None


@router.delete("/api/reader/klausurentwurf")
def delete_exam_draft(ctx: FeatureContext, kurs: str, id: str) -> dict:
    course = deps.require_course(kurs)
    try:
        return exam_layout.edit_draft(ctx.data_dir, course, id, delete=True)
    except ai.AIError as error:
        raise HTTPException(404, str(error)) from None


class PastExamStart(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")


class MistakesStart(BaseModel):
    id: str


@router.get("/api/reader/aufgabenausschnitt")
def task_excerpt(pfad: str, seite: int, unten: float, oben: float) -> Response:
    from pypdf.errors import PdfReadError

    path = deps.mirror_path(pfad)
    if path.suffix.lower() != ".pdf":
        raise HTTPException(400, "Nur PDF-Dateien")
    try:
        crop = task_pool.Crop(unten=unten, oben=oben)
        return Response(past_exams.excerpt(path, seite, crop), media_type="application/pdf")
    except (ai.AIError, ValueError, PdfReadError, OSError) as error:
        raise HTTPException(400, "Ungültige Seite oder ungültiger PDF-Ausschnitt") from error


@router.put("/api/reader/altklausuren")
def save_past_exam(ctx: FeatureContext, kurs: str, body: past_exams.PastExam) -> dict:
    course = deps.require_course(kurs)
    try:
        return past_exams.save(ctx.data_dir, course, body, deps.mirror_files())
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


class ImportRequest(BaseModel):
    pfad: str
    modus: Literal["aufgaben", "folien"]
    loesung_pfad: str | None = None  # nur „aufgaben“: separate Lösungs-PDF (sonst gleiche PDF)
    anzahl: int = Field(default=10, ge=3, le=15)  # nur „folien“
    von: int | None = Field(default=None, ge=1, le=5000)
    bis: int | None = Field(default=None, ge=1, le=5000)


@router.post("/api/reader/aufgaben-import")
def import_tasks(ctx: FeatureContext, body: ImportRequest) -> dict:
    """PDF-Einstieg: Aufgaben aus einer Altklausur oder einem Übungsblatt übernehmen („aufgaben“) oder Übungsfragen zu
    Folien erzeugen („folien“). Blockiert bis zu einigen Minuten, wie jede KI-Anfrage."""
    path, relative = _target(body.pfad)
    course = relative.split("/", 1)[0]
    provider, model = _ai()
    try:
        if body.modus == "folien":
            return importer.import_slides(ctx.data_dir, course, path, relative, body.anzahl, body.von, body.bis,
                                          deps.mirror_files(), provider, model)
        files = deps.mirror_files()
        solution = None
        if body.loesung_pfad and body.loesung_pfad != body.pfad:
            solution_path, solution_relative = _target(body.loesung_pfad)
            if solution_relative.split("/", 1)[0] != course:
                raise ai.AIError("Die Lösungs-PDF liegt in einem anderen Kurs")
            solution = (solution_path, solution_relative)
        elif not body.loesung_pfad:
            sibling = importer.find_solution(path, files)  # „Klausur 2024 Lösung.pdf“ neben „Klausur 2024.pdf“
            if sibling:
                solution = (sibling, core.nfc(sibling.relative_to(core.MIRROR_DIR.resolve()).as_posix()))
        result = importer.import_tasks(ctx.data_dir, course, path, relative, solution, files, provider, model)
        return {**result, "loesung": solution[1] if solution else None}
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


@router.post("/api/reader/altklausuren/start")
def start_past_exam(ctx: FeatureContext, kurs: str, body: PastExamStart) -> dict:
    course = deps.require_course(kurs)
    try:
        return exam_response(mock_exam.start_past_exam(ctx.data_dir, course, body.id))
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


@router.post("/api/reader/probeklausur/fehler-ueben")
def practice_exam_mistakes(ctx: FeatureContext, kurs: str, body: MistakesStart) -> dict:
    course = deps.require_course(kurs)
    try:
        return exam_response(mock_exam.retry_mistakes(ctx.data_dir, course, body.id))
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


class SessionStart(BaseModel):
    plan: str = Field(default="", max_length=64)
    thema: str = Field(default="", max_length=160)
    minuten: int = Field(default=15, ge=3, le=90)
    faellig: bool = False


@router.post("/api/reader/probeklausur/lernen")
def start_session(ctx: FeatureContext, kurs: str, body: SessionStart) -> dict:
    course = deps.require_course(kurs)
    try:
        return exam_response(sessions.start(ctx.data_dir, course, body.plan, body.thema, body.minuten, body.faellig))
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


class ReviewRequest(MistakesStart):
    aufgabe: int = Field(ge=0)
    art: str | None = None


@router.post("/api/reader/probeklausur/vertiefen")
def review_answer(ctx: FeatureContext, kurs: str, body: ReviewRequest) -> dict:
    course = deps.require_course(kurs)
    try:
        if body.art:
            return learning.correct(ctx.data_dir, course, body.id, body.aufgabe, body.art)
        return exam_response(mock_exam.similar(ctx.data_dir, course, body.id, body.aufgabe))
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


# --- Gemeinsamer Aufgabenpool (shared_pool.py) ---------------------------------------------


class PoolJoin(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=40)  # leer: neuen Pool anlegen
    automatisch: bool = False  # neue eigene Aufgaben ohne weiteren Klick teilen


class PoolAutomatic(BaseModel):
    an: bool


class PoolShare(BaseModel):
    ids: list[Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]] = Field(min_length=1, max_length=shared_pool.MAX_SHARE)
    thema: str = Field(default="", max_length=80)
    eigenstaendig: Literal[True]  # Bestätigung: selbst oder mit KI erstellt, nicht abgeschrieben


class PoolPractice(BaseModel):
    anzahl: int = Field(default=10, ge=1, le=exam_layout.MAX_TASKS)
    thema: str = Field(default="", max_length=80)


class PoolReport(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    grund: shared_pool.Reason


def _pool(action, *args):
    try:
        return action(*args)
    except ai.AIError as error:
        raise HTTPException(400, str(error)) from None


@router.get("/api/reader/pool")
def pool_overview(ctx: FeatureContext, kurs: str) -> dict:
    """Geladene Aufgaben ohne Lösungen und eigene Aufgaben, die sich teilen lassen. Ohne Netzabruf."""
    return shared_pool.overview(ctx.data_dir, deps.require_course(kurs))


@router.post("/api/reader/pool")
def pool_connect(ctx: FeatureContext, kurs: str, body: PoolJoin) -> dict:
    course = deps.require_course(kurs)
    _pool(shared_pool.connect, ctx.data_dir, course, body.code, body.automatisch)
    return shared_pool.overview(ctx.data_dir, course)


@router.patch("/api/reader/pool")
def pool_automatic(ctx: FeatureContext, kurs: str, body: PoolAutomatic) -> dict:
    """Automatisches Teilen für diesen Kurs ein- oder ausschalten."""
    course = deps.require_course(kurs)
    _pool(shared_pool.set_automatic, ctx.data_dir, course, body.an)
    return shared_pool.overview(ctx.data_dir, course)


@router.delete("/api/reader/pool")
def pool_disconnect(ctx: FeatureContext, kurs: str) -> dict:
    course = deps.require_course(kurs)
    shared_pool.disconnect(ctx.data_dir, course)
    return shared_pool.overview(ctx.data_dir, course)


@router.post("/api/reader/pool/aktualisieren")
def pool_refresh(ctx: FeatureContext, kurs: str) -> dict:
    course = deps.require_course(kurs)
    _pool(shared_pool.refresh, ctx.data_dir, course)
    return shared_pool.overview(ctx.data_dir, course)


@router.post("/api/reader/pool/code")
def pool_code(ctx: FeatureContext, kurs: str) -> dict:
    """Kurscode zum Einladen, nur auf ausdrücklichen Klick (er steht in keiner anderen Antwort)."""
    return {"code": _pool(shared_pool.invite_code, ctx.data_dir, deps.require_course(kurs))}


@router.post("/api/reader/pool/teilen")
def pool_share(ctx: FeatureContext, kurs: str, body: PoolShare) -> dict:
    course = deps.require_course(kurs)
    result = _pool(shared_pool.share, ctx.data_dir, course, body.ids, body.thema, deps.mirror_files())
    return {**result, "pool": shared_pool.overview(ctx.data_dir, course)}


@router.post("/api/reader/pool/ueben")
def pool_practice(ctx: FeatureContext, kurs: str, body: PoolPractice) -> dict:
    return exam_response(_pool(shared_pool.start, ctx.data_dir, deps.require_course(kurs), body.anzahl, body.thema))


@router.post("/api/reader/pool/melden")
def pool_report(ctx: FeatureContext, kurs: str, body: PoolReport) -> dict:
    course = deps.require_course(kurs)
    _pool(shared_pool.report, ctx.data_dir, course, body.id, body.grund)
    return shared_pool.overview(ctx.data_dir, course)


@router.delete("/api/reader/pool/aufgabe")
def pool_remove(ctx: FeatureContext, kurs: str, id: Annotated[str, Query(pattern=r"^[0-9a-f]{32}$")]) -> dict:
    course = deps.require_course(kurs)
    _pool(shared_pool.remove, ctx.data_dir, course, id)
    return shared_pool.overview(ctx.data_dir, course)


router.routes.extend(paper_api.router.routes)  # der Bausteinvertrag prüft die Routen einzeln


def rename_course(ctx: Context, old: str, new: str) -> None:
    logic.rename_folder(ctx.data_dir, old, new)
    sessions.rename_course(ctx.data_dir, old, new)
    mock_exam.rename_course(ctx.data_dir, old, new)
    exam_layout.rename_course(ctx.data_dir, old, new)
    past_exams.rename_course(ctx.data_dir, old, new)
    task_pool.rename_course(ctx.data_dir, old, new)
    lernstand.rename_course(ctx.data_dir, old, new)


def overview(ctx: Context, course: CourseView) -> dict:
    """Stand je Dokument für den Tab „Dokumente“ (Schlüssel: Pfad im Spiegel)."""
    result = {"stand": logic.course_stats(ctx.data_dir, course.name)}
    if sessions.available(ctx.data_dir, course.name):
        result["training"] = True
    if shared_pool.address():
        result["pool"] = True  # Tab „Aufgabenpool“ erst zeigen, wenn der Dienst eingerichtet ist
    return result


def start(ctx: Context) -> None:
    """Neue eigene Aufgaben automatisch teilen (nur Kurse, in denen es eingeschaltet ist; nie im Demo-Modus)."""
    if not ctx.demo:
        shared_pool.watch(ctx.data_dir, ctx.stopping, ctx.log, deps.mirror_files)


FEATURE = Feature(
    id="reader",
    name="Reader",
    kind="werkzeug",
    description="Dokumente im Vollbild lesen, passende Aufgaben üben und zeitgesteuerte Probeklausuren bearbeiten.",
    data_version=1,
    router=router,
    ui=("auspacken.js", "probeklausur.js", "aufgabenpool.js", "reader.js"),
    start=start,
    overview=overview,
    on_course_renamed=rename_course,
)
