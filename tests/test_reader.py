"""Reader: Fragen zur Seite und Bewertung. Nie ein echter KI-Aufruf: ai.complete wird ersetzt."""

import pytest
from fastapi.testclient import TestClient

import ai
import core
import ki_kontext
import markdown_docs
from app import app
from features import reader as reader_feature
from features.reader import logic

AUTH = {"x-app-token": "test-token"}
DOC = "Statistik/Vorlesung/07 Tests.pdf"
PAGES = "".join(f"## Seite {n}\nInhalt von Seite {n}\n\n" for n in range(1, 9))


@pytest.fixture(autouse=True)
def switched_on():
    core.save_config({**core.load_config(), "features": {"reader": {"enabled": True}}})


EXAM = "Statistik/Eigene Dateien/Altklausur/Klausur 2023.pdf"
EXAM_TEXT = "## Seite 1\nAufgabe 1: Teste H0 gegen H1 (Inhalt der Vorlesung).\n"
DATA = core.APP_DIR / "reader"


@pytest.fixture
def doc(monkeypatch):
    for relative in (DOC, EXAM, "Statistik/Eigene Dateien/Altklausur/Klausur 2023 Lösung.pdf"):
        path = core.MIRROR_DIR / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"%PDF-1.4 test")
    monkeypatch.setattr(markdown_docs, "ensure", lambda p, r, **kw: (EXAM_TEXT if "Klausur" in r else PAGES, "text"))
    return DOC


@pytest.fixture
def fake_ai(monkeypatch):
    calls = []

    def complete(provider, system, prompt, schema=None, model=None):
        calls.append({"provider": provider, "prompt": prompt, "schema": schema, "model": model})
        if schema is logic.QUESTIONS_SCHEMA:
            return {"fragen": [{"frage": "Was ist H0?", "seite": 7}, {"frage": "Was ist <b>H1</b>?", "seite": 99}]}
        if schema is logic.EXAM_SCHEMA:
            return {"aufgabe": "Teste H0 gegen H1 (Aufgabe 1).", "quelle": "Klausur 2023, Aufgabe 1"}
        n = prompt.count("<frage nr=")
        return {"bewertung": [{"urteil": "richtig" if i == 0 else "komisch", "rueckmeldung": "ok",
                               "musterantwort": "S. 7"} for i in range(n)]}

    monkeypatch.setattr(ai, "complete", complete)
    return calls


def _post(client, url, **body):
    return client.post(url, headers=AUTH, json=body)


def test_material_stops_at_the_current_page_and_checks_range():
    text, first, total = logic.material_upto(PAGES, 5)
    assert first == 1 and total == 8 and "Seite 5" in text and "Seite 6" not in text
    with pytest.raises(ai.AIError, match="hat 8 Seiten"):
        logic.material_upto(PAGES, 9)
    with pytest.raises(ai.AIError, match="keine Seiten"):
        logic.material_upto("Nur Text", 1)


def test_long_material_keeps_only_the_last_pages(monkeypatch):
    monkeypatch.setattr(logic, "MAX_CHARS", 80)
    text, first, _ = logic.material_upto(PAGES, 8)
    assert first > 1 and "Seite 8" in text and "Seite 1\n" not in text


def test_claude_runs_on_sonnet_other_providers_keep_their_model():
    assert logic.model_for(ai.CLAUDE_ABO, "claude-opus-5-5") == "claude-sonnet-5-5"
    assert logic.model_for("claude", None) == "claude-sonnet-5-5"
    assert logic.model_for("openai", "gpt-x") == "gpt-x"


def test_questions_are_stored_and_survive_a_new_request(doc, fake_ai):
    client = TestClient(app)
    answer = _post(client, "/api/reader/fragen", pfad=doc, seite=7, anzahl=2, schwerpunkt="  vor allem   Rechnen ")
    assert answer.status_code == 200
    data = answer.json()
    entry = data["runde"]
    assert entry["seite"] == 7 and entry["art"] == "fragen" and entry["bewertung"] is None
    assert entry["fragen"] == [{"frage": "Was ist H0?", "seite": 7}, {"frage": "Was ist <b>H1</b>?", "seite": 7}]
    assert entry["schwerpunkt"] == "vor allem Rechnen"
    assert data["stand"] == {"offen": 2, "richtig": 0, "gesamt": 0, "fehler": 0}
    prompt = fake_ai[0]["prompt"]
    assert "Seite 7" in prompt and "Seite 8" not in prompt and "genau 2 Verständnisfragen" in prompt
    assert "<schwerpunkt>vor allem Rechnen</schwerpunkt>" in prompt
    assert fake_ai[0]["model"] == "claude-sonnet-5-5"  # Standardanbieter in Tests: Claude-Abo
    again = client.get("/api/reader/verlauf", headers=AUTH, params={"pfad": doc}).json()  # „Projekt neu geöffnet“
    assert again["runden"] == [entry] and again["zuletzt"] == 7 and again["stand"]["offen"] == 2
    assert client.get("/api/reader/verlauf", headers=AUTH, params={"pfad": EXAM}).json()["runden"] == []


def test_page_count_is_reported_to_stop_paging_at_the_end(doc, tmp_path):
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(3):
        writer.add_blank_page(100, 100)
    with (core.MIRROR_DIR / DOC).open("wb") as file:
        writer.write(file)
    data = TestClient(app).get("/api/reader/verlauf", headers=AUTH, params={"pfad": DOC}).json()
    assert data["seiten"] == 3
    (core.MIRROR_DIR / DOC).write_bytes(b"kaputt")
    assert logic.page_count(core.MIRROR_DIR / DOC) is None  # nicht lesbar: kein Limit, kein Fehler


def test_draft_grade_and_status(doc, fake_ai):
    client = TestClient(app)
    entry = _post(client, "/api/reader/fragen", pfad=doc, seite=7, anzahl=2).json()["runde"]
    assert client.patch("/api/reader/runde", headers=AUTH,
                        json={"pfad": doc, "runde": entry["id"], "antworten": ["Nullhypothese"]}).json() == {"ok": True}
    stored = client.get("/api/reader/verlauf", headers=AUTH, params={"pfad": doc}).json()["runden"][0]
    assert stored["antworten"] == ["Nullhypothese", ""]
    graded = _post(client, "/api/reader/bewerten", pfad=doc, runde=entry["id"], antworten=["Nullhypothese", ""]).json()
    assert [r["urteil"] for r in graded["runde"]["bewertung"]["bewertung"]] == ["richtig", "offen"]  # unbekannt = offen
    assert graded["stand"] == {"offen": 0, "richtig": 1, "gesamt": 2, "fehler": 0}
    assert "(leer)" in fake_ai[-1]["prompt"]
    again = _post(client, "/api/reader/bewerten", pfad=doc, runde=entry["id"], antworten=["x"])
    assert again.status_code == 400 and "schon bewertet" in again.json()["detail"]
    assert _post(client, "/api/reader/bewerten", pfad=doc, runde="r0", antworten=[]).status_code == 400


def _grade(client, doc, entry, verdicts, monkeypatch):
    """Bewertet eine Runde mit festen Urteilen (ersetzt die KI)."""
    monkeypatch.setattr(ai, "complete", lambda *a, **k: {"bewertung": [
        {"urteil": v, "rueckmeldung": f"{v}!", "musterantwort": "Muster"} for v in verdicts]})
    return _post(client, "/api/reader/bewerten", pfad=doc, runde=entry["id"], antworten=["a"] * len(verdicts)).json()


def test_wrong_answers_enter_the_mistake_list_and_are_repeated_until_done(doc, fake_ai, monkeypatch):
    client = TestClient(app)
    entry = _post(client, "/api/reader/fragen", pfad=doc, seite=7, anzahl=2).json()["runde"]
    graded = _grade(client, doc, entry, ["falsch", "richtig"], monkeypatch)
    assert [(e["frage"], e["falsch"], e["erledigt"]) for e in graded["fehler"]] == [("Was ist H0?", 1, False)]
    assert graded["fehler"][0]["musterantwort"] == "Muster" and graded["stand"]["fehler"] == 1
    # Wiederholen: dieselbe Frage, ohne KI-Aufruf für die Fragen
    calls = len(fake_ai)
    rep = _post(client, "/api/reader/wiederholen", pfad=doc).json()
    assert len(fake_ai) == calls and rep["runde"]["art"] == "wiederholung"
    assert [f["frage"] for f in rep["runde"]["fragen"]] == ["Was ist H0?"]
    done = _grade(client, doc, rep["runde"], ["richtig"], monkeypatch)
    assert done["fehler"][0]["serie"] == 1 and not done["fehler"][0]["erledigt"] and done["stand"]["fehler"] == 1
    rep2 = _post(client, "/api/reader/wiederholen", pfad=doc).json()
    done = _grade(client, doc, rep2["runde"], ["richtig"], monkeypatch)
    assert done["fehler"][0]["erledigt"] is True and done["stand"]["fehler"] == 0  # zweimal in Folge richtig
    nothing = _post(client, "/api/reader/wiederholen", pfad=doc)
    assert nothing.status_code == 400 and "Keine offenen Fehler" in nothing.json()["detail"]


def test_a_wrong_repeat_resets_the_streak_and_partial_counts_as_a_mistake(doc, fake_ai, monkeypatch):
    client = TestClient(app)
    entry = _post(client, "/api/reader/fragen", pfad=doc, seite=7, anzahl=2).json()["runde"]
    _grade(client, doc, entry, ["teilweise", "offen"], monkeypatch)  # offen (leer) ist kein Fehler
    assert [e["frage"] for e in logic.mistakes(DATA, doc)] == ["Was ist H0?"]
    rep = _post(client, "/api/reader/wiederholen", pfad=doc).json()["runde"]
    _grade(client, doc, rep, ["richtig"], monkeypatch)
    rep = _post(client, "/api/reader/wiederholen", pfad=doc).json()["runde"]
    again = _grade(client, doc, rep, ["falsch"], monkeypatch)["fehler"][0]
    assert (again["falsch"], again["serie"], again["erledigt"]) == (2, 0, False)


def test_mistakes_survive_wegklicken_and_can_be_deleted(doc, fake_ai, monkeypatch):
    client = TestClient(app)
    entry = _post(client, "/api/reader/fragen", pfad=doc, seite=7, anzahl=2).json()["runde"]
    graded = _grade(client, doc, entry, ["falsch", "falsch"], monkeypatch)
    answer = client.delete("/api/reader/runde", headers=AUTH, params={"pfad": doc, "runde": entry["id"]}).json()
    assert answer["runden"] == [] and len(answer["fehler"]) == 2  # die Fehlerliste bleibt
    key = graded["fehler"][0]["id"]
    removed = client.delete("/api/reader/fehler", headers=AUTH, params={"pfad": doc, "id": key}).json()
    assert removed["stand"]["fehler"] == 1
    assert client.delete("/api/reader/fehler", headers=AUTH, params={"pfad": EXAM, "id": key}).json()["fehler"] == []
    assert len(logic.mistakes(DATA, doc)) == 1  # fremdes Dokument löscht nichts


def test_mistakes_are_listed_per_course_and_move_with_a_rename(doc, fake_ai, monkeypatch):
    client = TestClient(app)
    entry = _post(client, "/api/reader/fragen", pfad=doc, seite=7, anzahl=2).json()["runde"]
    _grade(client, doc, entry, ["falsch", "richtig"], monkeypatch)
    assert logic.course_stats(DATA, "Statistik")[DOC]["fehler"] == 1
    assert logic.mistakes(DATA, course="Mathe") == []
    logic.rename_folder(DATA, "Statistik", "Statistik I")
    moved = logic.mistakes(DATA, course="Statistik I")
    assert [e["pfad"] for e in moved] == [DOC.replace("Statistik/", "Statistik I/")]
    assert moved[0]["id"] == logic.mistake_id(moved[0]["pfad"], "Was ist H0?")


def test_my_mistakes_page_lists_all_courses_and_repeats_selected_ones(doc, fake_ai, monkeypatch):
    client = TestClient(app)
    entry = _post(client, "/api/reader/fragen", pfad=doc, seite=7, anzahl=2).json()["runde"]
    graded = _grade(client, doc, entry, ["falsch", "falsch"], monkeypatch)
    logic.record_mistakes(DATA, "Mathe/Skript.pdf", [{"frage": "Was ist 1+1?", "seite": 1}],
                          [{"urteil": "falsch", "rueckmeldung": "", "musterantwort": "2"}], ["3"])
    page = client.get("/api/reader/fehler", headers=AUTH).json()
    assert page["offen"] == 3 and [k["kurs"] for k in page["kurse"]] == ["Statistik", "Mathe"]  # meiste offene zuerst
    assert client.get("/api/reader/fehler").status_code in (401, 403)
    one = graded["fehler"][1]["id"]
    rep = _post(client, "/api/reader/wiederholen", pfad=doc, ids=[one]).json()["runde"]
    assert [f["frage"] for f in rep["fragen"]] == [graded["fehler"][1]["frage"]]
    assert _post(client, "/api/reader/wiederholen", pfad=doc, ids=["gibtsnicht"]).status_code == 400


def test_claude_link_carries_course_document_and_page(doc, fake_ai, monkeypatch):
    import urllib.parse

    import app_platform

    opened = []
    monkeypatch.setattr(app_platform, "open_url", opened.append)
    client = TestClient(app)
    answer = _post(client, "/api/reader/claude", pfad=doc, seite=7).json()
    [url] = opened
    assert url.startswith("claude://claude.ai/new?q=") and answer["ok"]
    text = urllib.parse.unquote(url.split("q=", 1)[1])
    assert text == answer["text"] and DOC in text and "Seite 7" in text and "save_study_result" in text
    assert 'course="Statistik"' in text and len(url) < 14000
    assert _post(client, "/api/reader/claude", pfad="../x.pdf", seite=1).status_code in (400, 404)


def test_discarding_a_round_removes_it_and_the_status(doc, fake_ai):
    client = TestClient(app)
    first = _post(client, "/api/reader/fragen", pfad=doc, seite=3).json()["runde"]
    second = _post(client, "/api/reader/fragen", pfad=doc, seite=4).json()["runde"]
    answer = client.delete("/api/reader/runde", headers=AUTH, params={"pfad": doc, "runde": first["id"]}).json()
    assert [r["id"] for r in answer["runden"]] == [second["id"]] and answer["stand"]["offen"] == 2
    client.delete("/api/reader/runde", headers=AUTH, params={"pfad": doc, "runde": second["id"]})
    assert logic.rounds(DATA, doc) == [] and logic.load(DATA)["dokumente"] == {}


@pytest.mark.parametrize(("relative", "text", "kept", "excluded"), [
    (
        "Statistik/Übungen/Blatt 4.pdf",
        "## Seite 1\n1. Bestimmen Sie den Median der folgenden Stichprobe.\n(a) 2, 4, 6\n"
        "2. Berechnen Sie anschließend die Varianz.\n",
        ["Bestimmen Sie den Median", "Berechnen Sie anschließend"],
        [],
    ),
    (
        "Statistik/Exercises/Case.pdf",
        "## Seite 1\nExercise 01: Business Model Impact 4.0\n"
        "Exercise 02: Holistic Understanding\nOpen Questions & Feedback\n"
        "## Seite 2\nTask 1\nPlease assess the alternatives.\n"
        "1. Identify two trade-offs between the options.\n2.1 How would you measure success?\n",
        ["Please assess the alternatives", "Identify two trade-offs", "How would you measure success"],
        ["Business Model Impact", "Holistic Understanding"],
    ),
])
def test_numbered_tasks_find_actual_prompts_instead_of_agenda_titles(relative, text, kept, excluded, monkeypatch):
    path = core.MIRROR_DIR / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4 test")
    monkeypatch.setattr(markdown_docs, "ensure", lambda path, relative: (text, "text"))
    pool = logic.numbered_tasks("Statistik", "", [path], logic.EXERCISE_PATH)
    tasks = [task for _, task in pool[relative]]
    assert len(tasks) == len(kept)
    assert all(fragment in task for fragment, task in zip(kept, tasks, strict=True))
    assert all(fragment not in task for fragment in excluded for task in tasks)

def test_matching_exercise_uses_original_task_and_excludes_solutions(doc, monkeypatch, fake_ai):
    exercise = "Statistik/Übungen/Blatt 1.pdf"
    solution = "Statistik/Übungen/Blatt 1 Lösung.pdf"
    other_course = "Mathematik/Übungen/Blatt 1.pdf"
    lecture = "## Seite 1\nMedian und Quartile\n## Seite 2\nLineare Regression und Residuen"
    sources = {
        doc: lecture,
        exercise: "## Seite 1\nAufgabe 1: Bestimme den Median.\nAufgabe 2: Berechne die Residuen der Regression.",
        solution: "## Seite 1\nAufgabe 1: Residuen und Regression – Musterlösung.",
        other_course: "## Seite 1\nAufgabe 1: Residuen und Regression.",
    }
    for source in (exercise, solution, other_course):
        path = core.MIRROR_DIR / source
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"%PDF-1.4 test")
    monkeypatch.setattr(markdown_docs, "ensure", lambda path, relative: (sources.get(relative, EXAM_TEXT), "text"))

    response = _post(TestClient(app), "/api/reader/uebung", pfad=doc, seite=2)
    assert response.status_code == 200
    entry = response.json()["runde"]
    assert entry["art"] == "uebung"
    assert entry["fragen"] == [{
        "frage": "Aufgabe 2: Berechne die Residuen der Regression.",
        "seite": 2,
        "quelle": "Blatt 1.pdf, S. 1",
        "quelle_pfad": "Statistik/Übungen/Blatt 1.pdf",
        "quelle_seiten": [1],
    }]
    assert not fake_ai


def test_matching_exercise_reports_empty_pool(doc, fake_ai):
    response = _post(TestClient(app), "/api/reader/uebung", pfad=doc, seite=2)
    assert response.status_code == 400
    assert "Keine passende nummerierte Übung" in response.json()["detail"]
    assert not fake_ai


def test_exam_task_picks_from_exams_without_solutions(doc, fake_ai):
    client = TestClient(app)
    answer = _post(client, "/api/reader/altklausur", pfad=doc, seite=5, schwerpunkt="Folie 5")
    assert answer.status_code == 200
    entry = answer.json()["runde"]
    assert entry["art"] == "altklausur" and entry["seite"] == 5
    assert entry["fragen"] == [{"frage": "Teste H0 gegen H1 (Aufgabe 1).", "seite": 5,
                                "quelle": "Klausur 2023, Aufgabe 1",
                                "quelle_pfad": "Statistik/Eigene Dateien/Altklausur/Klausur 2023.pdf",
                                "quelle_seiten": [1]}]
    prompt = fake_ai[0]["prompt"]
    assert 'altklausur pfad="Statistik/Eigene Dateien/Altklausur/Klausur 2023.pdf"' in prompt
    assert "Lösung" not in prompt and "Seite 6" not in prompt and "Folie 5" in prompt


def test_exam_task_needs_an_exam_with_text(doc, fake_ai, monkeypatch):
    (core.MIRROR_DIR / EXAM).unlink()
    answer = _post(TestClient(app), "/api/reader/altklausur", pfad=doc, seite=2)
    assert answer.status_code == 400 and "Keine Altklausur" in answer.json()["detail"]
    assert not fake_ai


def _exams(count):
    """Wie echte Klausuren: langes Deckblatt vorn, Aufgaben hinten; nur Klausur 7 fragt nach dem Deflator."""
    cover = "Grundlagen der Volkswirtschaftslehre. Hinweise zum Lösungsbogen und Taschenrechner. " * 40
    return [(f"VWL/Klausur {n}.pdf", f"## Seite 1\n{cover}\n## Seite 2\nMonopol und Grenzkosten im Markt {n}\n"
             f"## Seite 3\n{'Berechnen Sie den BIP-Deflator.' if n == 7 else 'Nash-Gleichgewicht im Spiel.'}\n"
             f"## Seite 4\nTabelle zur Aufgabe {n}\n") for n in range(25)]


LECTURE = ("## Seite 1\nGrundlagen der Volkswirtschaftslehre\nMonopol, Grenzkosten\n"
           + "".join(f"## Seite {n}\nGrundlagen der Volkswirtschaftslehre\nFolie\n" for n in range(2, 6))
           + "## Seite 6\nGrundlagen der Volkswirtschaftslehre\nBIP-Deflator: nominales durch reales BIP\n")


def test_exam_pages_are_chosen_by_topic_not_by_position(monkeypatch):
    monkeypatch.setattr(logic, "EXAM_CHARS", 400)  # reicht nie für ein Deckblatt je Klausur
    chosen = logic.select_exam_pages(_exams(25), LECTURE, 6, "")
    assert [key[:2] for key in chosen if key[0] == "VWL/Klausur 7.pdf"] == [("VWL/Klausur 7.pdf", 3),
                                                                           ("VWL/Klausur 7.pdf", 4)]
    assert sum(len(text) for *_, text in chosen) <= 400 and not any("Hinweise" in text for *_, text in chosen)
    wished = logic.select_exam_pages(_exams(25), LECTURE, 6, "Nash-Gleichgewicht")
    assert any("Nash" in text for *_, text in wished)
    assert logic.select_exam_pages([("a.pdf", "## Seite 1\nxyz")], LECTURE, 6, "") == []
    assert logic.select_exam_pages([("a.docx", "Der Deflator ohne Seiten")], LECTURE, 6, "")[0][1] == 1


def test_exam_task_says_when_nothing_fits(doc, fake_ai, monkeypatch):
    client = TestClient(app)
    reply = {"gefunden": False, "aufgabe": "Nur das Deckblatt liegt vor", "quelle": ""}
    monkeypatch.setattr(ai, "complete", lambda *a: reply)
    answer = _post(client, "/api/reader/altklausur", pfad=doc, seite=5)
    assert answer.status_code == 400 and "passt keine Aufgabe" in answer.json()["detail"]
    assert client.get("/api/reader/verlauf", headers=AUTH, params={"pfad": doc}).json()["runden"] == []


def test_wrong_number_of_verdicts_is_an_error(doc, fake_ai, monkeypatch):
    client = TestClient(app)
    entry = _post(client, "/api/reader/fragen", pfad=doc, seite=3).json()["runde"]
    monkeypatch.setattr(ai, "complete", lambda *a, **k: {"bewertung": []})
    answer = _post(client, "/api/reader/bewerten", pfad=doc, runde=entry["id"], antworten=["a"])
    assert answer.status_code == 400 and "unvollständig" in answer.json()["detail"]
    assert logic.get_round(DATA, doc, entry["id"])["bewertung"] is None  # nichts gespeichert


def test_scanned_document_and_ai_errors_are_explained(doc, fake_ai, monkeypatch):
    client = TestClient(app)
    monkeypatch.setattr(markdown_docs, "ensure", lambda p, r, **kw: ("", "gescannt"))
    answer = _post(client, "/api/reader/fragen", pfad=doc, seite=1)
    assert answer.status_code == 400 and "gescannt" in answer.json()["detail"]
    monkeypatch.setattr(markdown_docs, "ensure", lambda p, r, **kw: (PAGES, "text"))
    monkeypatch.setattr(ai, "complete", lambda *a, **k: (_ for _ in ()).throw(ai.AIError("Limit erreicht")))
    answer = _post(client, "/api/reader/fragen", pfad=doc, seite=1)
    assert answer.status_code == 400 and answer.json()["detail"] == "Limit erreicht"
    assert logic.rounds(DATA, doc) == []  # fehlgeschlagene Anfrage hinterlässt keine Runde


def test_reader_checks_token_path_and_input(doc, fake_ai):
    client = TestClient(app)
    assert client.post("/api/reader/fragen", json={"pfad": doc, "seite": 1}).status_code == 403
    assert client.get("/api/reader/verlauf", params={"pfad": doc}).status_code == 403
    assert client.delete("/api/reader/runde", params={"pfad": doc, "runde": "r1"}).status_code == 403
    assert client.patch("/api/reader/runde", json={}).status_code == 403
    assert client.post("/api/reader/bewerten", json={}).status_code == 403
    assert client.post("/api/reader/altklausur", json={}).status_code == 403
    assert client.post("/api/reader/wiederholen", json={"pfad": doc}).status_code == 403
    assert client.delete("/api/reader/fehler", params={"pfad": doc, "id": "x"}).status_code == 403
    assert _post(client, "/api/reader/fragen", pfad="../../etc/passwd", seite=1).status_code == 404
    assert _post(client, "/api/reader/fragen", pfad=doc, seite=0).status_code == 422
    assert _post(client, "/api/reader/fragen", pfad=doc, seite=1, schwerpunkt="x" * 501).status_code == 422
    assert not fake_ai


def test_overview_reports_the_status_per_document_and_follows_a_rename(doc, fake_ai):
    client = TestClient(app)
    _post(client, "/api/reader/fragen", pfad=doc, seite=2, anzahl=2)
    assert logic.course_stats(DATA, "Statistik") == {DOC: {"offen": 2, "richtig": 0, "gesamt": 0, "fehler": 0}}
    assert logic.course_stats(DATA, "Mathe") == {}
    logic.rename_folder(DATA, "Statistik", "Statistik I")
    assert list(logic.course_stats(DATA, "Statistik I")) == [DOC.replace("Statistik/", "Statistik I/")]
    assert reader_feature.FEATURE.overview is reader_feature.overview


def test_reader_is_off_by_default(doc, fake_ai):
    core.save_config({**core.load_config(), "features": {}})
    assert _post(TestClient(app), "/api/reader/fragen", pfad=doc, seite=1).status_code == 404


def test_mock_exam_grading_leaves_other_courses_writable_and_handles_rename(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from features.reader import mock_exam

    def tasks(course, current, files, pattern):
        return {f"{course}/Übungen/Blatt.pdf": [(1, f"Aufgabe {i}: Berechne {i} + {i}.") for i in range(1, 5)]}

    monkeypatch.setattr(logic, "numbered_tasks", tasks)
    first = mock_exam.start(tmp_path, "Statistik", 30, [])
    assert len({task["frage"] for task in first["aufgaben"]}) == mock_exam.TASK_COUNT
    mock_exam.save_answers(tmp_path, "Statistik", first["id"], ["2", "", ""], submit=True)
    in_provider, release = Event(), Event()

    def complete(*args):
        in_provider.set()
        assert release.wait(5)
        return {"bewertung": [{"urteil": "richtig"}]}

    monkeypatch.setattr(ai, "complete", complete)

    def update_other_course():
        second = mock_exam.start(tmp_path, "Analysis", 30, [])
        mock_exam.save_answers(tmp_path, "Analysis", second["id"], ["Entwurf", "", ""])
        mock_exam.rename_course(tmp_path, "Statistik", "Statistik neu")

    with ThreadPoolExecutor(max_workers=2) as pool:
        grading = pool.submit(mock_exam.evaluate, tmp_path, "Statistik", first["id"], "claude-abo", None)
        try:
            assert in_provider.wait(5)
            pool.submit(update_other_course).result(timeout=3)
        finally:
            release.set()
        assert grading.result(timeout=3)["bewertung"][0]["urteil"] == "richtig"
    assert mock_exam.current(tmp_path, "Statistik") is None
    renamed = mock_exam.current(tmp_path, "Statistik neu")
    assert renamed["bewertung"] is not None
    assert all(task["pfad"].startswith("Statistik neu/") for task in renamed["aufgaben"])
    assert mock_exam.current(tmp_path, "Analysis")["antworten"][0] == "Entwurf"


def test_mock_exam_restores_saved_answers_and_ignores_late_changes(doc, monkeypatch):
    from types import SimpleNamespace

    from features.reader import mock_exam

    clock = SimpleNamespace(time=lambda: 1000)
    monkeypatch.setattr(mock_exam, "time", clock)
    calls = []

    def evaluate(provider, system, prompt, schema, model):
        calls.append(prompt)
        return {"bewertung": [{"urteil": "richtig", "rueckmeldung": "Richtig.", "musterantwort": "H0 testen."}]}

    monkeypatch.setattr(ai, "complete", evaluate)
    client = TestClient(app)
    url = "/api/reader/probeklausur?kurs=Statistik"
    start = _post(client, url, minuten=15)
    assert start.status_code == 200
    attempt = start.json()["versuch"]
    assert attempt["ende"] == 1900
    assert len(attempt["aufgaben"]) == 1
    assert attempt["aufgaben"][0]["quelle"] == "Klausur 2023.pdf, S. 1"
    assert _post(client, url, minuten=15).status_code == 400
    assert _post(client, "/api/reader/probeklausur?kurs=Anderer Kurs", minuten=15).status_code == 404

    answers = {"id": attempt["id"], "antworten": ["Entwurf vor Fristablauf"]}
    saved = client.patch(url, headers=AUTH, json=answers)
    assert saved.status_code == 200
    assert client.get(url, headers=AUTH).json()["versuch"]["antworten"] == answers["antworten"]

    clock.time = lambda: 1900
    finish_url = "/api/reader/probeklausur/auswerten?kurs=Statistik"
    late = {"id": attempt["id"], "antworten": ["Zu spät"]}
    finished = _post(client, finish_url, **late)
    assert finished.status_code == 200
    assert finished.json()["versuch"]["antworten"] == answers["antworten"]
    assert finished.json()["versuch"]["bewertung"][0]["urteil"] == "richtig"
    assert "Entwurf vor Fristablauf" in calls[0] and "Zu spät" not in calls[0]
    assert _post(client, finish_url, **late).json()["versuch"] == finished.json()["versuch"]
    assert len(calls) == 1
    assert _post(client, url, minuten=15).status_code == 200
    assert client.patch(url, headers=AUTH, json=answers).status_code == 400


def test_mock_exam_can_retry_evaluation_after_provider_failure(doc, monkeypatch):
    client = TestClient(app)
    url = "/api/reader/probeklausur?kurs=Statistik"
    finish_url = "/api/reader/probeklausur/auswerten?kurs=Statistik"
    attempt = _post(client, url, minuten=30).json()["versuch"]

    def fail(*args):
        raise ai.AIError("Testfehler")

    monkeypatch.setattr(ai, "complete", fail)
    answer = {"id": attempt["id"], "antworten": ["Meine Antwort"]}
    assert _post(client, finish_url, **answer).status_code == 400
    stored = client.get(url, headers=AUTH).json()["versuch"]
    assert stored["abgegeben"] and stored["bewertung"] is None
    assert stored["antworten"] == answer["antworten"]

    monkeypatch.setattr(ai, "complete", lambda *args: {"bewertung": [{"urteil": "teilweise"}]})
    retry = _post(client, finish_url, id=attempt["id"], antworten=["Neuer Text"])
    assert retry.status_code == 200
    assert retry.json()["versuch"]["antworten"] == answer["antworten"]
    assert retry.json()["versuch"]["bewertung"] == [{"urteil": "teilweise", "fehlerpool": True}]
    assert _post(client, finish_url, **answer).status_code == 200
    mistakes = logic.mistakes(DATA, EXAM)
    assert len(mistakes) == 1 and mistakes[0]["falsch"] == 1


def test_external_layout_controls_future_exams_and_keeps_running_exam_stable(doc, fake_ai):
    client = TestClient(app)
    url = "/api/reader/probeklausur?kurs=Statistik"
    layout_url = "/api/reader/klausurlayout?kurs=Statistik"
    draft_url = "/api/reader/klausurentwurf?kurs=Statistik"
    layout = {
        "minuten": 45, "punkte": 60,
        "abschnitte": [{"titel": "Teil A", "format": "multiple-choice", "anzahl": 1, "punkte_pro_aufgabe": 60}],
        "belege": [{"art": "altklausur", "pfad": EXAM, "seite": 1, "nachweis": "Vorgaben auf dem Deckblatt.",
                    "belegt": ["dauer", "punkte", "abschnitte"]}],
    }
    assert _post(client, url).status_code == 400
    assert client.put(layout_url, headers=AUTH, json={"revision": 0, "layout": layout}).json()["revision"] == 1
    assert _post(client, url, layout_revision=1).status_code == 400
    draft = {"revision": 1, "aufgaben": [{"abschnitt": "Teil A", "frage": "Was ergibt 2 + 2?",
                                         "optionen": ["3", "4"], "richtig": [1], "loesung": "2 + 2 = 4."}]}
    assert client.put(draft_url, headers=AUTH, json=draft).status_code == 200
    started = _post(client, url, layout_revision=1).json()
    attempt = started["versuch"]
    assert attempt["gesamtpunkte"] == 60 and attempt["layout_revision"] == 1
    assert 2699 < attempt["ende"] - started["serverzeit"] <= 2700
    assert {"richtig", "loesung"}.isdisjoint(attempt["aufgaben"][0])
    layout["minuten"] = 60
    layout["punkte"] = layout["abschnitte"][0]["punkte_pro_aufgabe"] = 45
    changed = client.put(layout_url, headers=AUTH, json={"revision": 1, "layout": layout})
    assert changed.json()["revision"] == 2 and changed.json()["entwurf"]
    assert client.put(layout_url, headers=AUTH, json={"revision": 1, "layout": layout}).status_code == 400
    running = client.get(url, headers=AUTH).json()["versuch"]
    assert running["ende"] == attempt["ende"] and running["gesamtpunkte"] == 60
    graded = _post(client, "/api/reader/probeklausur/auswerten?kurs=Statistik", id=attempt["id"], antworten=["1"])
    assert graded.json()["versuch"]["bewertung"][0]["punkte"] == 60
    assert not fake_ai
    assert _post(client, url, layout_revision=1).status_code == 400
    newer = _post(client, url, layout_revision=2).json()
    assert newer["versuch"]["gesamtpunkte"] == 45
    assert 3599 < newer["versuch"]["ende"] - newer["serverzeit"] <= 3600


def test_layout_rejects_missing_sources_and_inconsistent_totals(doc):
    client = TestClient(app)
    url = "/api/reader/klausurlayout?kurs=Statistik"
    layout = {
        "minuten": 45, "punkte": 3,
        "abschnitte": [{"titel": "Teil A", "format": "freitext", "anzahl": 1, "punkte_pro_aufgabe": 2}],
        "belege": [{"art": "mock-examen", "pfad": "Statistik/Fehlt.pdf", "nachweis": "Deckblatt.",
                    "belegt": ["dauer", "punkte", "abschnitte"]}],
    }
    assert client.put(url, headers=AUTH, json={"revision": 0, "layout": layout}).status_code == 422
    layout["punkte"] = 2
    assert client.put(url, headers=AUTH, json={"revision": 0, "layout": layout}).status_code == 400
    assert client.get(url, headers=AUTH).json()["layout"] is None


def _layout_config(sections, minutes=30):
    points = sum(s["anzahl"] * s["punkte_pro_aufgabe"] for s in sections)
    return exam_layout_model().model_validate({
        "minuten": minutes, "punkte": points, "abschnitte": sections,
        "belege": [{"art": "altklausur", "pfad": EXAM, "nachweis": "Deckblatt.",
                    "belegt": ["dauer", "punkte", "abschnitte"]}],
    })


def exam_layout_model():
    from features.reader import exam_layout
    return exam_layout.Layout


def test_mock_exam_grades_multiple_choice_by_key_and_gives_free_text_the_expectation(tmp_path, monkeypatch):
    from features.reader import mock_exam

    prompts = []

    def complete(provider, system, prompt, schema=None, model=None):
        prompts.append(prompt)
        return {"bewertung": [{"urteil": "teilweise", "rueckmeldung": "fast", "musterantwort": "x"}]}

    monkeypatch.setattr(ai, "complete", complete)
    attempt = {
        "id": "a", "ende": 0, "abgegeben": True, "bewertung": None,
        "aufgaben": [
            {"abschnitt": "A", "frage": "MC", "optionen": ["1", "2", "3"], "richtig": [0, 2], "loesung": "Weil.",
             "punkte": 4},
            {"abschnitt": "A", "frage": "MC2", "optionen": ["1", "2"], "richtig": [1], "loesung": "Darum.",
             "punkte": 4},
            {"abschnitt": "A", "frage": "MC3", "optionen": ["1", "2"], "richtig": [1], "loesung": "Darum.",
             "punkte": 4},
            {"abschnitt": "B", "frage": "Frei", "optionen": [], "richtig": [], "loesung": "Erwartung H0 ablehnen.",
             "punkte": 10},
        ],
        "antworten": ["2,0", "0", "", "Antwort"],
    }
    grades = mock_exam._grade(attempt, "claude-abo", None)
    assert [g["urteil"] for g in grades] == ["richtig", "falsch", "offen", "teilweise"]
    assert [g["punkte"] for g in grades] == [4, 0, 0, 5]
    assert grades[0]["musterantwort"].startswith("1, 3.")
    assert len(prompts) == 1 and "Erwartung H0 ablehnen." in prompts[0]
    assert "Weil." not in prompts[0] and "MC2" not in prompts[0]


def test_exam_layout_draft_survives_only_structurally_matching_changes(tmp_path):
    from features.reader import exam_layout

    sections = [{"titel": "A", "format": "freitext", "anzahl": 1, "punkte_pro_aufgabe": 10}]
    assert exam_layout.get(tmp_path, "Statistik") == {"revision": 0, "layout": None}
    with pytest.raises(ai.AIError, match="Klausurlayout"):
        exam_layout.save_draft(tmp_path, "Statistik", exam_layout.Draft(
            revision=1, aufgaben=[{"abschnitt": "A", "frage": "?", "loesung": "!"}]))
    source = core.MIRROR_DIR / EXAM
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"%PDF-1.4 test")
    update = exam_layout.LayoutUpdate(revision=0, layout=_layout_config(sections))
    exam_layout.save(tmp_path, "Statistik", update, [source])
    exam_layout.save_draft(tmp_path, "Statistik", exam_layout.Draft(
        revision=1, aufgaben=[{"abschnitt": "A", "frage": "?", "loesung": "!"}]))
    more_time = exam_layout.LayoutUpdate(revision=1, layout=_layout_config(sections, minutes=60))
    assert exam_layout.save(tmp_path, "Statistik", more_time, [source])["entwurf"] is True
    two = [{**sections[0], "anzahl": 2}]
    restructured = exam_layout.LayoutUpdate(revision=2, layout=_layout_config(two, minutes=60))
    result = exam_layout.save(tmp_path, "Statistik", restructured, [source])
    assert result["revision"] == 3 and result["entwurf"] is False
    with pytest.raises(ai.AIError, match="Revision"):
        exam_layout.save_draft(tmp_path, "Statistik", exam_layout.Draft(
            revision=1, aufgaben=[{"abschnitt": "A", "frage": "?", "loesung": "!"}]))


def test_exam_layout_rename_moves_evidence_paths(tmp_path):
    from features.reader import exam_layout

    source = core.MIRROR_DIR / EXAM
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"%PDF-1.4 test")
    sections = [{"titel": "A", "format": "freitext", "anzahl": 1, "punkte_pro_aufgabe": 10}]
    exam_layout.save(tmp_path, "Statistik", exam_layout.LayoutUpdate(
        revision=0, layout=_layout_config(sections)), [source])
    exam_layout.rename_course(tmp_path, "Statistik", "Statistik neu")
    assert exam_layout.get(tmp_path, "Statistik") == {"revision": 0, "layout": None}
    moved = exam_layout.get(tmp_path, "Statistik neu")["layout"]["belege"][0]["pfad"]
    assert moved == EXAM.replace("Statistik/", "Statistik neu/", 1)


def test_several_drafts_become_tiles_with_history(doc, fake_ai):
    client = TestClient(app)
    url = "/api/reader/probeklausur?kurs=Statistik"
    layout_url = "/api/reader/klausurlayout?kurs=Statistik"
    draft_url = "/api/reader/klausurentwurf?kurs=Statistik"
    layout = {
        "minuten": 45, "punkte": 10,
        "abschnitte": [{"titel": "Teil A", "format": "multiple-choice", "anzahl": 1, "punkte_pro_aufgabe": 10}],
        "belege": [{"art": "altklausur", "pfad": EXAM, "seite": 1, "nachweis": "Deckblatt.",
                    "belegt": ["dauer", "punkte", "abschnitte"]}],
    }
    client.put(layout_url, headers=AUTH, json={"revision": 0, "layout": layout})

    def task(frage):
        return {"abschnitt": "Teil A", "frage": frage, "optionen": ["3", "4"], "richtig": [1], "loesung": "4."}

    first = client.put(draft_url, headers=AUTH, json={"revision": 1, "titel": "Klausur 2024", "aufgaben": [task("A?")]})
    again = client.put(draft_url, headers=AUTH, json={"revision": 1, "aufgaben": [task("A?")]})
    assert len(first.json()["entwuerfe"]) == 1 and len(again.json()["entwuerfe"]) == 1
    client.put(draft_url, headers=AUTH, json={"revision": 1, "aufgaben": [task("B?")]})
    tiles = client.get(url, headers=AUTH).json()["kacheln"]
    assert [t["titel"] for t in tiles] == ["Klausur 2024", "Probeklausur 2"]
    assert all(t["passt"] and t["versuche"] == 0 and t["bester"] is None for t in tiles)

    wrong = _post(client, url, layout_revision=1, entwurf_id="gibtsnicht")
    assert wrong.status_code == 400
    started = _post(client, url, layout_revision=1, entwurf_id=tiles[0]["id"]).json()["versuch"]
    running = client.get(url, headers=AUTH).json()["kacheln"][0]
    assert running["laufend"] and running["beantwortet"] == 0
    finish = "/api/reader/probeklausur/auswerten?kurs=Statistik"
    assert _post(client, finish, id=started["id"], antworten=["0"]).status_code == 200
    retry = _post(client, url, layout_revision=1, entwurf_id=tiles[0]["id"]).json()["versuch"]
    assert _post(client, finish, id=retry["id"], antworten=["1"]).status_code == 200
    hidden = client.get(url, headers=AUTH).json()  # verdeckt, bis die Person es auspackt
    assert hidden["ergebnis"] == {"verdeckt": True, "titel": retry["titel"]}
    assert hidden["kacheln"][0]["bester"] == 0
    _post(client, "/api/reader/klausurbogen/auspacken?kurs=Statistik", id=retry["id"])
    done = client.get(url, headers=AUTH).json()["kacheln"]
    assert (done[0]["versuche"], done[0]["bester"], done[0]["letzter"], done[0]["laufend"]) == (2, 100, 100, False)
    assert done[1]["versuche"] == 0
    # Ohne Angabe gewinnt der neueste Entwurf.
    newest = _post(client, url, layout_revision=1).json()["versuch"]
    assert newest["entwurf_id"] == done[1]["id"]


def test_legacy_single_draft_still_counts_as_a_tile(tmp_path):
    from features.reader import exam_layout

    task = {"abschnitt": "A", "frage": "?", "optionen": [], "richtig": [], "loesung": "!"}
    layout = _layout_config([{"titel": "A", "format": "freitext", "anzahl": 1, "punkte_pro_aufgabe": 10}])
    core.save_json(tmp_path / exam_layout.FILE_NAME, {"Statistik": {
        "revision": 1, "layout": layout.model_dump(mode="json"), "entwurf": [task]}})
    public = exam_layout.public(tmp_path, "Statistik")
    assert public["entwurf"] and [d["id"] for d in public["entwuerfe"]] == ["alt"]
    exam_layout.save_draft(tmp_path, "Statistik", exam_layout.Draft(
        revision=1, titel="Neu", aufgaben=[{**task, "frage": "??"}]))
    assert [d["titel"] for d in exam_layout.public(tmp_path, "Statistik")["entwuerfe"]] == ["Entwurf", "Neu"]

@pytest.mark.parametrize("modus", ["klausur", "sofort"])
def test_exam_feedback_mode_controls_when_solutions_and_mistakes_appear(doc, fake_ai, modus):
    import mcp_server

    client = TestClient(app)
    prefix = "/api/reader/probeklausur"
    url = f"{prefix}?kurs=Statistik"
    layout = {
        "minuten": 60, "punkte": 2,
        "abschnitte": [{"titel": "A", "format": "multiple-choice", "anzahl": 2, "punkte_pro_aufgabe": 1}],
        "belege": [{"art": "altklausur", "pfad": EXAM, "seite": 1, "nachweis": "Vorgaben auf dem Deckblatt.",
                    "belegt": ["dauer", "punkte", "abschnitte"]}],
    }
    assert client.put("/api/reader/klausurlayout?kurs=Statistik", headers=AUTH,
                      json={"revision": 0, "layout": layout}).status_code == 200
    draft = {"revision": 1, "aufgaben": [
        {"abschnitt": "A", "frage": f"Was ergibt {n}+1?", "optionen": [str(n), str(n+1)],
         "richtig": [1], "loesung": f"{n}+1={n+1}."} for n in (2, 4)
    ]}
    assert client.put("/api/reader/klausurentwurf?kurs=Statistik", headers=AUTH, json=draft).status_code == 200
    v = _post(client, url, layout_revision=1, modus=modus).json()["versuch"]
    assert v["modus"] == modus and (v["ende"] is None) == (modus == "sofort")
    assert all("loesung" not in task for task in v["aufgaben"])
    question = {"id": v["id"], "aufgabe": 0, "antwort": "0"}
    checked = _post(client, f"{prefix}/feedback?kurs=Statistik", **question)
    if modus == "sofort":
        assert checked.status_code == 200
        attempt = checked.json()["versuch"]
        assert attempt["sofortfeedback"]["0"]["urteil"] == "falsch"
        assert attempt["sofortfeedback"]["0"]["fehlerpool"] is True
        assert "2+1=3" in attempt["sofortfeedback"]["0"]["musterantwort"]
        assert "1" not in attempt["sofortfeedback"] and attempt["bewertung"] is None
        before = mcp_server.read_study_mistakes("Statistik")
        assert before["gesamt"] == 1 and before["fehler"][0]["letzte_antwort"] == "2"
        replay = _post(client, f"{prefix}/feedback?kurs=Statistik", **{**question, "antwort": "1"})
        assert replay.json()["versuch"]["antworten"][0] == "0"
    else:
        assert checked.status_code == 400
        assert mcp_server.read_study_mistakes("Statistik")["gesamt"] == 0
    answers = ["1" if modus == "sofort" else "0", "1"]
    finished = _post(client, f"{prefix}/auswerten?kurs=Statistik", id=v["id"], antworten=answers)
    assert finished.status_code == 200
    result = finished.json()["versuch"]
    assert result["antworten"] == ["0", "1"]
    assert [g["urteil"] for g in result["bewertung"]] == ["falsch", "richtig"]
    assert mcp_server.read_study_mistakes("Statistik")["fehler"][0]["falsch"] == 1
    assert not fake_ai


def test_past_exam_uses_verified_keys_and_can_repeat_own_mistakes(doc, fake_ai):
    from pypdf import PdfWriter

    question_pdf = "Statistik/Altklausuren/2024.pdf"
    answer_pdf = "Statistik/Altklausuren/2024 Lösung.pdf"
    for relative in (question_pdf, answer_pdf):
        pdf = core.MIRROR_DIR / relative
        pdf.parent.mkdir(parents=True, exist_ok=True)
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        writer.write(pdf)
    client = TestClient(app)
    course = "?kurs=Statistik"
    exam = {"id": "2024", "titel": "Klausur 2024", "pfad": question_pdf, "aufgaben": [
        {"nummer": "3.1", "seite": 1, "frage": "Was ergibt 2+2?", "optionen": ["3", "4"],
         "loesung": {"pfad": answer_pdf, "seite": 1, "richtig": [1], "loesungsweg": "2+2=4."}},
        {"nummer": "3.2", "seite": 1, "frage": "Was ergibt 3+3?", "optionen": ["6", "7"]},
    ]}
    exam["aufgaben"][0]["seite"] = 2
    assert client.put("/api/reader/altklausuren" + course, headers=AUTH, json=exam).status_code == 400
    exam["aufgaben"][0]["seite"] = 1
    assert client.put("/api/reader/altklausuren" + course, headers=AUTH, json=exam).status_code == 200
    view = client.get("/api/reader/probeklausur" + course, headers=AUTH).json()
    assert view["altklausuren"] == [{"id": "2024", "titel": "Klausur 2024", "aufgaben": 2, "belegt": 1}]
    started = _post(client, "/api/reader/altklausuren/start" + course, id="2024").json()["versuch"]
    assert started["modus"] == "sofort" and started["ende"] is None
    assert [task["nummer"] for task in started["aufgaben"]] == ["3.1", "3.2"]
    assert started["aufgaben"][0]["pfad"] == question_pdf
    assert "richtig" not in started["aufgaben"][0] and "loesungsquelle" not in started["aufgaben"][0]

    prefix = "/api/reader/probeklausur"
    unrated = _post(client, f"{prefix}/feedback" + course, id=started["id"], aufgabe=1, antwort="0").json()
    assert unrated["versuch"]["sofortfeedback"]["1"]["urteil"] == "offen"
    wrong = _post(client, f"{prefix}/feedback" + course, id=started["id"], aufgabe=0, antwort="0").json()
    grade = wrong["versuch"]["sofortfeedback"]["0"]
    assert grade["urteil"] == "falsch" and grade["loesungsquelle"] == {"pfad": answer_pdf, "seite": 1}
    assert logic.mistakes(DATA, question_pdf)[0]["falsch"] == 1
    assert _post(client, f"{prefix}/auswerten" + course, id=started["id"], antworten=["0", "0"]).is_success

    repeat = _post(client, f"{prefix}/fehler-ueben" + course, id=started["id"]).json()["versuch"]
    assert repeat["fehleruebung"] and repeat["antworten"] == [""]
    assert [task["nummer"] for task in repeat["aufgaben"]] == ["3.1"]
    checked = _post(client, f"{prefix}/feedback" + course, id=repeat["id"], aufgabe=0, antwort="1").json()
    assert checked["versuch"]["sofortfeedback"]["0"]["urteil"] == "richtig"
    assert logic.mistakes(DATA, question_pdf)[0]["serie"] == 1
    assert _post(client, f"{prefix}/auswerten" + course, id=repeat["id"], antworten=["1"]).is_success
    assert logic.mistakes(DATA, question_pdf)[0]["serie"] == 1
    assert not fake_ai


def test_learning_state_collects_app_answers_with_guessed_topic_and_allows_correction(doc):
    from features.reader import lernstand

    client = TestClient(app)

    folder = core.APP_DIR / "reader"
    lernstand.record_question(folder, "Statistik", "Was ist ein p-Wert?", "p-Wert", "Unterschied p-Wert und Alpha")
    lernstand.record_results(folder, "Statistik", [
        {"frage": "Erkläre den p-Wert genau", "urteil": "falsch"},
        {"frage": "Etwas ganz anderes", "urteil": "richtig"}])
    data = client.get("/api/reader/lernstand", params={"kurs": "Statistik"}, headers=AUTH).json()["kurse"][0]
    rows = {r["id"]: r for r in data["themen"]}
    assert rows["p-Wert"]["belegt"]["falsch"] == 1 and rows["p-Wert"]["fragen"] == 1
    assert rows["p-Wert"]["einschaetzung"] == "erst ein Ergebnis"
    assert rows["p-Wert"]["vermutet"] == 1  # Thema aus dem Fragetext abgeleitet
    assert rows["ohne Zuordnung"]["belegt"]["richtig"] == 1
    [guess] = data["zuordnen"]
    assert guess["art"] == "Antwort"
    fixed = client.patch("/api/reader/lernstand", json={"kurs": "Statistik", "id": guess["id"], "thema": "Tests"},
                         headers=AUTH)
    assert fixed.status_code == 200
    again = client.get("/api/reader/lernstand", params={"kurs": "Statistik"}, headers=AUTH).json()["kurse"][0]
    assert again["zuordnen"] == [] and "Tests" in again["alle_themen"]
    assert client.patch("/api/reader/lernstand", json={"kurs": "Statistik", "id": "frage:nix"},
                        headers=AUTH).status_code == 404

def test_draft_can_be_renamed_and_removed(doc, fake_ai):
    client = TestClient(app)
    layout_url = "/api/reader/klausurlayout?kurs=Statistik"
    draft_url = "/api/reader/klausurentwurf?kurs=Statistik"
    layout = {
        "minuten": 45, "punkte": 10,
        "abschnitte": [{"titel": "Teil A", "format": "freitext", "anzahl": 1, "punkte_pro_aufgabe": 10}],
        "belege": [{"art": "altklausur", "pfad": EXAM, "seite": 1, "nachweis": "Deckblatt.",
                    "belegt": ["dauer", "punkte", "abschnitte"]}],
    }
    client.put(layout_url, headers=AUTH, json={"revision": 0, "layout": layout})
    for frage in ("A?", "B?"):
        client.put(draft_url, headers=AUTH, json={"revision": 1, "aufgaben": [
            {"abschnitt": "Teil A", "frage": frage, "loesung": "!"}]})
    first, second = client.get(layout_url, headers=AUTH).json()["entwuerfe"]
    renamed = client.patch(f"{draft_url}&id={first['id']}", headers=AUTH, json={"titel": "Altklausur 2024"})
    assert [d["titel"] for d in renamed.json()["entwuerfe"]] == ["Altklausur 2024", second["titel"]]
    removed = client.delete(f"{draft_url}&id={first['id']}", headers=AUTH)
    assert [d["id"] for d in removed.json()["entwuerfe"]] == [second["id"]]
    assert client.delete(f"{draft_url}&id={first['id']}", headers=AUTH).status_code == 404
    assert client.patch(f"{draft_url}&id=x", headers=AUTH, json={"titel": ""}).status_code == 422


def test_learning_state_reuses_topics_named_earlier_in_the_same_report():
    from features.reader import lernstand

    folder = core.APP_DIR / "reader"
    lernstand.record_results(folder, "Analysis", [
        {"frage": "Wann ist A positiv definit?", "urteil": "falsch", "thema": "Definitheit"},
        {"frage": "Definitheit prüfen", "urteil": "falsch"}])
    row = next(r for r in lernstand.state(folder, "Analysis")["themen"] if r["id"] == "Definitheit")
    assert row["belegt"]["falsch"] == 2 and row["vermutet"] == 1 and row["einschaetzung"] == "Schwierigkeiten"


def test_questions_become_due_for_recall_and_advance_with_results(monkeypatch):
    from features.reader import lernstand, sessions

    folder = core.APP_DIR / "reader"
    clock = {"now": 1_000_000.0}
    monkeypatch.setattr(lernstand, "time", lambda: clock["now"])
    lernstand.record_question(folder, "Analysis", "Was ist ein Sattelpunkt?", "Extrema", "Extremum oder Sattelpunkt",
                              repeat="sinnvoll", reason="nur kurz nachgefragt")
    assert lernstand.state(folder, "Analysis")["auffrischen"] == []  # erst morgen
    clock["now"] += 86400
    due = lernstand.state(folder, "Analysis")
    assert [e["thema"] for e in due["auffrischen"]] == ["Extrema"] and "nur kurz nachgefragt" in due["markdown"]
    row = next(r for r in due["themen"] if r["id"] == "Extrema")
    assert row["einschaetzung"] == "neu nachgefragt"  # Nachfrage ist keine Schwäche
    lernstand.record_results(folder, "Analysis", [{"frage": "Sattelpunkt?", "urteil": "richtig", "thema": "Extrema"}])
    assert lernstand.state(folder, "Analysis")["auffrischen"] == []  # richtig: nächster Abstand (3 Tage)
    clock["now"] += 3 * 86400
    assert len(lernstand.state(folder, "Analysis")["auffrischen"]) == 1
    lernstand.record_question(folder, "Analysis", "Nochmal: Sattelpunkt?", "Extrema")  # erneut gefragt: wieder 1 Tag
    clock["now"] += 86400
    entry = lernstand.state(folder, "Analysis")["auffrischen"][0]
    assert entry["stufe"] == 0
    lernstand.record_results(folder, "Analysis", [{"frage": "x", "urteil": "falsch", "thema": "Extrema"}])
    assert core.load_json(folder / lernstand.FILE, {})["Analysis"]["auffrischen"]["Extrema"]["stufe"] == 0
    for _ in range(len(sessions.DAYS)):  # „Kann ich schon“ bis die Reihe durch ist
        try:
            lernstand.mark_known(folder, "Analysis", "Extrema")
        except KeyError:
            break
    assert "Extrema" not in core.load_json(folder / lernstand.FILE, {})["Analysis"]["auffrischen"]


def test_recall_endpoint_and_daily_limit(doc):
    from features.reader import lernstand

    client = TestClient(app)
    folder = core.APP_DIR / "reader"
    for topic in ("A-Thema", "B-Thema", "C-Thema", "D-Thema"):
        lernstand.record_question(folder, "Statistik", f"Frage zu {topic}", topic, repeat="sinnvoll")
    data = core.load_json(folder / lernstand.FILE, {})
    for entry in data["Statistik"]["auffrischen"].values():
        entry["faellig"] = 1.0
    core.save_json(folder / lernstand.FILE, data)
    state = client.get("/api/reader/lernstand", params={"kurs": "Statistik"}, headers=AUTH).json()["kurse"][0]
    assert len(state["auffrischen"]) == lernstand.DAILY_LIMIT
    ok = client.post("/api/reader/lernstand/gekonnt", json={"kurs": "Statistik", "thema": "A-Thema"}, headers=AUTH)
    assert ok.status_code == 200
    gone = client.post("/api/reader/lernstand/gekonnt", json={"kurs": "Statistik", "thema": "B-Thema",
                                                                "verwerfen": True}, headers=AUTH)
    assert gone.status_code == 200
    assert "B-Thema" not in core.load_json(folder / lernstand.FILE, {})["Statistik"]["auffrischen"]
    missing = client.post("/api/reader/lernstand/gekonnt", json={"kurs": "Statistik", "thema": "Z"}, headers=AUTH)
    assert missing.status_code == 404


def test_question_without_claude_assessment_is_never_scheduled():
    from features.reader import lernstand

    folder = core.APP_DIR / "reader"
    lernstand.record_question(folder, "Analysis", "Lange geklärt?", "Extrema", repeat="nicht_noetig",
                              reason="ausführlich")
    lernstand.record_question(folder, "Analysis", "Noch eine", "Gradient")
    assert not core.load_json(folder / lernstand.FILE, {})["Analysis"]["auffrischen"]
    lernstand.record_question(folder, "Analysis", "Nochmal Extrema?", "Extrema")  # keine Regel ohne Vormerkung
    assert not core.load_json(folder / lernstand.FILE, {})["Analysis"]["auffrischen"]


def test_scanned_pages_are_practised_and_graded_from_images(doc, fake_ai, monkeypatch):
    seen = []

    def look(provider, system, prompt, images, schema, model=None):
        seen.append([p.name for p in images])
        return ai.complete(provider, system, prompt, schema, model)

    monkeypatch.setattr(markdown_docs, "ensure", lambda p, r, **kw: ("", "gescannt"))
    monkeypatch.setattr(logic.page_context.page_images, "pdf_pages",
                        lambda f, start, count: (9, [b"jpg"] * count))
    monkeypatch.setattr(ai, "look", look)
    client = TestClient(app)
    entry = _post(client, "/api/reader/fragen", pfad=doc, seite=7).json()["runde"]
    graded = _post(client, "/api/reader/bewerten", pfad=doc, runde=entry["id"], antworten=["a", "b"])
    assert graded.status_code == 200
    assert seen == [["seite-5.jpg", "seite-6.jpg", "seite-7.jpg"]] * 2


def test_claude_link_takes_the_conversation_along_and_stays_short():
    from features.reader import claude_link

    talk = [{"frage": f"Frage {n}", "antwort": "Wort " * 400, "seite": n} for n in range(1, 10)]
    text = claude_link.prompt("Statistik", DOC, 9, None, talk)
    assert len(text) <= claude_link.MAX_PROMPT and text.endswith("Meine Frage:")
    assert "Frage 9" in text and "Frage 3 " not in text and text.index("Frage 8") < text.index("Frage 9")
    assert "schon gefragt" not in claude_link.prompt("Statistik", DOC, 9)


def test_claude_link_allows_marked_extras_and_only_marks_logged_questions():
    from features.reader import claude_link

    talk = [{"frage": "Was ist H0?", "antwort": "a", "eingetragen": True},
            {"frage": "Wann ist die Klausur?", "antwort": "b", "eingetragen": False}]
    text = claude_link.prompt("Statistik", DOC, 3, None, talk)
    assert "view_pages" in text and "Lerntaktiken" in text and "nur aus meinen Unterlagen" not in text
    assert "Frage [im Lernstand]: Was ist H0?" in text and "- Frage: Wann ist die Klausur?" in text


def test_feedback_is_split_into_right_missing_and_wrong(doc, fake_ai, monkeypatch):
    client = TestClient(app)
    entry = _post(client, "/api/reader/fragen", pfad=doc, seite=7, anzahl=2).json()["runde"]
    monkeypatch.setattr(ai, "complete", lambda *a, **k: {"bewertung": [
        {"urteil": "teilweise", "stimmt": "Beispiel passt.", "zusatz": "Preiskrieg.",
         "fehlt": "Das Muster.", "falsch": "",
         "musterantwort": "M"},
        {"urteil": "falsch", "stimmt": "", "fehlt": "", "falsch": "„H1“ ist nicht H0.", "musterantwort": "M"}]})
    graded = _post(client, "/api/reader/bewerten", pfad=doc, runde=entry["id"], antworten=["a", "b"]).json()
    first, second = graded["runde"]["bewertung"]["bewertung"]
    assert first["rueckmeldung"] == ("Stimmt: Beispiel passt. Passt, steht nicht im Material: Preiskrieg. "
                                     "Fehlt: Das Muster.")
    assert "falsch" not in first and second["falsch"] == "„H1“ ist nicht H0."
    assert graded["fehler"][0]["rueckmeldung"]  # die Fehlerliste bekommt denselben Text


def test_follow_up_questions_stay_with_their_task(doc, fake_ai, monkeypatch):
    client = TestClient(app)
    entry = _post(client, "/api/reader/fragen", pfad=doc, seite=7, anzahl=2).json()["runde"]
    ask = {"pfad": doc, "runde": entry["id"], "nr": 0, "text": "Was genau ist falsch?"}
    early = client.post("/api/reader/nachfrage", headers=AUTH, json=ask)
    assert early.status_code == 400 and "bewerteten" in early.json()["detail"]
    graded = _grade(client, doc, entry, ["falsch", "richtig"], monkeypatch)
    prompts = []

    def reply(provider, system, prompt, schema=None, model=None):
        prompts.append(prompt)
        return {"antwort": f"Antwort {len(prompts)}"}

    monkeypatch.setattr(ai, "complete", reply)
    first = client.post("/api/reader/nachfrage", headers=AUTH, json=ask).json()["nachfragen"]
    assert first[0]["antwort"] == "Antwort 1"
    thread = client.post("/api/reader/nachfrage", headers=AUTH, json={**ask, "text": "Und warum?"}).json()["nachfragen"]
    assert [t["frage"] for t in thread] == ["Was genau ist falsch?", "Und warum?"]
    assert "<urteil>falsch</urteil>" in prompts[-1] and "<deine_antwort>Antwort 1</deine_antwort>" in prompts[-1]
    assert "Seite 7" in prompts[-1] and prompts[-1].endswith("Rückfrage: Und warum?")
    stored = client.get("/api/reader/verlauf", headers=AUTH, params={"pfad": doc}).json()
    assert len(stored["runden"][0]["nachfragen"]["0"]) == 2 and "1" not in stored["runden"][0]["nachfragen"]
    assert stored["stand"] == graded["stand"]  # Urteil und Fehlerliste bleiben
    left = client.delete("/api/reader/nachfrage", headers=AUTH,
                         params={"pfad": doc, "runde": entry["id"], "nr": 0, "id": thread[0]["id"]}).json()
    assert [t["frage"] for t in left["nachfragen"]] == ["Und warum?"]
    monkeypatch.setattr(ai, "complete", lambda *a, **k: {"antwort": ""})
    assert client.post("/api/reader/nachfrage", headers=AUTH, json=ask).status_code == 400
    assert client.post("/api/reader/nachfrage", headers=AUTH, json={**ask, "nr": 5}).status_code == 400
    assert client.post("/api/reader/nachfrage", json=ask).status_code in (401, 403)


def test_follow_up_knows_the_learning_state_and_writes_one_hint(doc, fake_ai, monkeypatch):
    core.update_config(lambda config: config.setdefault("features", {}).update(reader={"enabled": True}))
    ki_kontext.update_profile("Allgemein", "- Erklärt bitte mit Beispielen")
    client = TestClient(app)
    entry = _post(client, "/api/reader/fragen", pfad=doc, seite=7, anzahl=2).json()["runde"]
    _grade(client, doc, entry, ["falsch", "richtig"], monkeypatch)
    calls = []

    def reply(provider, system, prompt, schema=None, model=None):
        calls.append((prompt, model))
        return {"antwort": "So.", "fachfrage": True, "thema": "Hypothesentest", "unklar": "H0 gegen H1"}

    monkeypatch.setattr(ai, "complete", reply)
    ask = {"pfad": doc, "runde": entry["id"], "nr": 0, "text": "Was genau ist falsch?"}
    thread = client.post("/api/reader/nachfrage", headers=AUTH, json=ask).json()["nachfragen"]
    thread = client.post("/api/reader/nachfrage", headers=AUTH,
                         json={**ask, "ganz": True, "tiefe": "gruendlich"}).json()["nachfragen"]
    assert "Erklärt bitte mit Beispielen" in calls[0][0] and "Nachgefragt" not in calls[0][0]  # noch ohne Thema
    assert "Thema „Hypothesentest“" in calls[1][0] and "zuletzt unklar: H0 gegen H1" in calls[1][0]
    assert [model for _, model in calls] == ["claude-sonnet-5-5", "claude-opus-5-5"]
    assert "ganzes Dokument" in calls[1][0] and "ganzes Dokument" not in calls[0][0]
    assert [t["modell"] for t in thread] == ["Claude Sonnet 5.5", "Claude Opus 5.5"]
    hints = core.load_json(core.APP_DIR / "reader" / "lernstand.json", {})["Statistik"]["hinweise"]
    assert [(h["thema"], h["schwierigkeit"]) for h in hints] == [("Hypothesentest", "H0 gegen H1")]
    assert hints[0]["aufgabe"] == entry["fragen"][0]["frage"][:200]  # „Was genau ist falsch?“ sagt allein nichts
    assert client.get("/api/reader/verlauf", headers=AUTH, params={"pfad": doc}).json()["tiefe"] == "gruendlich"
    client.delete("/api/reader/nachfrage", headers=AUTH,
                  params={"pfad": doc, "runde": entry["id"], "nr": 0, "id": thread[0]["id"]})
    assert core.load_json(core.APP_DIR / "reader" / "lernstand.json", {})["Statistik"]["hinweise"] == []


def test_graded_answers_get_a_guessed_topic(doc, fake_ai, monkeypatch):
    client = TestClient(app)
    entry = _post(client, "/api/reader/fragen", pfad=doc, seite=7, anzahl=2).json()["runde"]
    monkeypatch.setattr(ai, "complete", lambda *a, **k: {"bewertung": [
        {"urteil": "richtig", "thema": "Hypothesentest", "musterantwort": "M"},
        {"urteil": "falsch", "thema": "", "musterantwort": "M"}]})
    _post(client, "/api/reader/bewerten", pfad=doc, runde=entry["id"], antworten=["a", "b"])
    state = client.get("/api/reader/lernstand", headers=AUTH, params={"kurs": "Statistik"}).json()["kurse"][0]
    row = next(t for t in state["themen"] if t["name"] == "Hypothesentest")
    assert row["belegt"]["richtig"] == 1 and row["vermutet"] == 1
    assert [z["thema"] for z in state["zuordnen"]] == ["Hypothesentest"]  # lässt sich korrigieren


def test_grading_keeps_error_confidence_and_topic_editable_in_place(doc, fake_ai, monkeypatch):
    client = TestClient(app)
    entry = _post(client, "/api/reader/fragen", pfad=doc, seite=7, anzahl=2).json()["runde"]
    client.patch("/api/reader/runde", headers=AUTH, json={"pfad": doc, "runde": entry["id"], "antworten": ["a", "b"],
                                                          "sicherheit": ["sicher", ""]})
    stored = client.get("/api/reader/verlauf", headers=AUTH, params={"pfad": doc}).json()["runden"][0]
    assert stored["sicherheit"] == ["sicher", ""]  # bleibt nach Schließen und Neustart
    systems = []

    def reply(provider, system, prompt, schema=None, model=None):
        systems.append((system, prompt))
        return {"bewertung": [
            {"urteil": "falsch", "musterantwort": "M", "thema": "Sammelthema", "fehler": "Hält H0 für bewiesen.",
             "fehlerart": "Verständnis"},
            {"urteil": "richtig", "musterantwort": "M", "thema": "Sammelthema", "fehler": "", "fehlerart": ""}]}

    monkeypatch.setattr(ai, "complete", reply)
    graded = _post(client, "/api/reader/bewerten", pfad=doc, runde=entry["id"], antworten=["a", "b"],
                   sicherheit=["sicher", ""]).json()
    assert "ohne Annahmen über die Person" in systems[0][0] and "<lernkontext" not in systems[0][1]
    first = graded["runden"][0]["bewertung"]["bewertung"][0]
    assert first["zuordnung"] == "vermutet" and "Sammelthema" in graded["themen"]
    event = core.load_json(DATA / "lernereignisse.json", {})["Statistik"][first["ereignis"].partition(":")[2]]
    assert (event["fehler"], event["fehlerart"], event["sicherheit"]) == ("Hält H0 für bewiesen.", "Verständnis",
                                                                          "sicher")
    client.patch("/api/reader/lernstand", headers=AUTH, json={"kurs": "Statistik", "id": first["ereignis"],
                                                              "thema": "Hypothesentests"})
    rated = client.get("/api/reader/verlauf", headers=AUTH,
                       params={"pfad": doc}).json()["runden"][0]["bewertung"]["bewertung"]
    assert [r["thema"] for r in rated] == ["Hypothesentests", "Sammelthema"] and rated[0]["zuordnung"] == "bestaetigt"
    monkeypatch.setattr(ai, "complete", lambda p, system, prompt, *a, **k: systems.append((system, prompt)) or
                        {"fragen": [{"frage": "Neu?", "seite": 7}]})
    _post(client, "/api/reader/fragen", pfad=doc, seite=7, anzahl=1)
    assert "Hält H0 für bewiesen." in systems[-1][1] and "zuerst offene Fehler" in systems[-1][0]
