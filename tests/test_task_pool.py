"""Aufgabenpool nur mit künstlichen Kursen und PDF-Seiten prüfen."""

from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pypdf import PdfReader, PdfWriter

import ai
import core
import mcp_server
from app import app
from features.reader import mock_exam, past_exams, task_pool

DATA = core.APP_DIR / "reader"
AUTH = {"x-app-token": "test-token"}
PDF = "Test/Klausur.pdf"


@pytest.fixture
def sample():
    core.save_config({**core.load_config(), "features": {"reader": {"enabled": True}}})
    path = core.MIRROR_DIR / PDF
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = PdfWriter()
    for _ in range(3):
        writer.add_blank_page(width=200, height=300)
    writer.write(str(path))
    return {"id": "test", "titel": "Test", "pfad": PDF, "aufgaben": [
        {"nummer": "1", "frage": "1 + 1?", "optionen": ["1", "2"], "seite": 1,
         "ausschnitt": {"unten": 10, "oben": 150},
         "loesung": {"pfad": PDF, "seite": 3, "richtig": [1], "loesungsweg": "Zwei."}}]}


def save(sample, course="Test"):
    exam = past_exams.PastExam.model_validate(sample)
    past_exams.save(DATA, course, exam, [core.MIRROR_DIR / exam.pfad])
    return past_exams.get(DATA, course, "test")["pool"]


def test_reimport_topic_revision_and_mcp(sample):
    q = sample["aufgaben"][0]
    q["themen"] = [{"thema_id": "summe", "von": "manuell", "status": "bestaetigt"}]
    first = save(sample)
    assert first == save(sample)
    q["themen"] = [{"thema_id": "produkt", "von": "ki"}]
    assert first == save(sample)
    before = mock_exam.start_past_exam(DATA, "Test", "test")
    q["frage"] = "Wie viel ist 1 + 1?"
    changed, = save(sample)
    assert first[0]["aufgabe_id"] == changed["aufgabe_id"]
    assert changed["revision"] == 2
    assert mock_exam.current(DATA, "Test") == before
    result = mcp_server.read_task_pool("Test", "test")
    assert result["aufgaben"][0]["revision"] == 2
    assert "loesung" not in result["aufgaben"][0]


def test_group_and_rename(sample):
    sample["gruppen"] = [{"id": "fall", "kontext": "Gemeinsamer Fall", "seiten": [1, 2], "punkte": 9}]
    sample["aufgaben"] = [{"gruppe_id": "fall", "frage": kind, "typ": kind, "nummer": str(i),
                           "seite": 1, "weitere_seiten": [2]} for i, kind in enumerate(["rechnung", "freitext"])]
    old = save(sample)
    assert all(t["punkte"] is None and not t["loesung"] for t in old)
    assert old[0]["gruppe"]["punkte"] == 9
    assert past_exams.questions(past_exams.get(DATA, "Test", "test"))[1]["frage"].startswith("Gemeinsamer Fall")
    (core.MIRROR_DIR / "Test").rename(core.MIRROR_DIR / "Neu")
    past_exams.rename_course(DATA, "Test", "Neu")
    task_pool.rename_course(DATA, "Test", "Neu")
    sample["pfad"] = "Neu/Klausur.pdf"
    new = save(sample, "Neu")
    assert [task_pool.reference(t) for t in old] == [task_pool.reference(t) for t in new]


def test_invalid_sources_and_formats(sample):
    with pytest.raises(ValidationError):
        save({**sample, "schema_version": 2})
    q = sample["aufgaben"][0]
    for field, value in [("gruppe_id", "fehlt"), ("weitere_seiten", [4]), ("typ", "rechnung"),
                         ("ausschnitt", {"unten": 2, "oben": 301})]:
        with pytest.raises(ai.AIError):
            save({**sample, "aufgaben": [{**q, field: value}]})
    save(sample)
    q["nummer"] = "3"
    with pytest.raises(ai.AIError):
        save(sample)


def test_excerpt_limits(sample):
    client = TestClient(app)
    url = "/api/reader/aufgabenausschnitt"
    params = {"pfad": PDF, "seite": 1, "unten": 10, "oben": 150}
    assert client.get(url, params=params).status_code in (401, 403)
    result = client.get(url, params=params, headers=AUTH)
    assert result.status_code == 200
    pages = PdfReader(BytesIO(result.content)).pages
    assert len(pages) == 1 and pages[0].cropbox.height == 140
    for changes in [{"pfad": "../fremd.pdf"}, {"seite": 4}, {"oben": 500}, {"unten": 160}]:
        assert client.get(url, params={**params, **changes}, headers=AUTH).status_code in (400, 404)


def test_correct_guess_repeated_without_mistake(sample):
    save(sample)
    a = mock_exam.start_past_exam(DATA, "Test", "test")
    mock_exam.save_answers(DATA, "Test", a["id"], ["1"], guesses=[0])
    mock_exam.save_answers(DATA, "Test", a["id"], ["1"], submit=True)
    rated = mock_exam.evaluate(DATA, "Test", a["id"], "", None)
    assert rated["bewertung"][0]["urteil"] == "richtig"
    assert not (DATA / "fehler.json").exists()
    retry = mock_exam.retry_mistakes(DATA, "Test", a["id"])
    assert len(retry["aufgaben"]) == 1 and not retry.get("geraten")


def test_review_and_similar(sample):
    from features.reader import learning

    sample["titel"] = "Test 2024"
    sample["aufgaben"][0]["themen"] = [{"thema_id": "summe", "von": "ki"}]
    save(sample)
    a = mock_exam.start_past_exam(DATA, "Test", "test")
    mock_exam.feedback(DATA, "Test", a["id"], 0, "0", "", None)
    learning.correct(DATA, "Test", a["id"], 0, "Rechenfehler")
    mock_exam.save_answers(DATA, "Test", a["id"], ["0"], submit=True)
    mock_exam.evaluate(DATA, "Test", a["id"], "", None)
    report = learning.summary(DATA, "Test")
    assert report["ereignisse"] == 1 and report["fehlerarten"] == {"Rechenfehler": 1}
    with pytest.raises(ai.AIError):
        mock_exam.similar(DATA, "Test", a["id"], 0)
    other = past_exams.PastExam.model_validate({**sample, "id": "test2", "titel": "Test 2023"})
    past_exams.save(DATA, "Test", other, [core.MIRROR_DIR / PDF])
    b = mock_exam.similar(DATA, "Test", a["id"], 0)
    assert b["aufgaben"][0]["klausur_id"] == "test2"


def test_radar_counts_exam_once_and_excludes_keys(sample):
    q = sample["aufgaben"][0]
    q["themen"] = [{"thema_id": "summe", "von": "ki"}]
    sample["aufgaben"].append({**q, "nummer": "2"})
    save(sample)
    client = TestClient(app)
    result = client.get("/api/reader/probeklausur?kurs=Test", headers=AUTH).json()["radar"]
    row, = result["themen"]
    assert row["anzahl"] == 2 and row["quellen"] == ["Test"] and row["vorschlaege"] == 2
    assert "loesung" not in str(result)


def test_find_reference(sample):
    import markdown_docs

    path = core.MIRROR_DIR / "Test/Skript.pdf"
    path.write_bytes((core.MIRROR_DIR / PDF).read_bytes())
    markdown_docs.save(path, "Test/Skript.pdf",
                       "## Seite 1\nInhaltsverzeichnis Grenzwerte\n## Seite 2\nGrenzwert", "text")
    result = TestClient(app).get("/api/reader/fundstellen?kurs=Test&thema=grenzwerte", headers=AUTH)
    assert [t["seite"] for t in result.json()["treffer"]] == [2]
