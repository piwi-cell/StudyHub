"""PDF-Einstieg: Aufgaben aus einer PDF übernehmen oder aus Folien erzeugen. Nie ein echter KI-Aufruf."""

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

import ai
import core
import markdown_docs
from app import app
from features.reader import importer, past_exams, radar, sessions

AUTH = {"x-app-token": "test-token"}
DATA = core.APP_DIR / "reader"
EXAM = "Statistik/Altklausuren/Klausur 2024.pdf"
SOLUTION = "Statistik/Altklausuren/Klausur 2024 Lösung.pdf"
SLIDES = "Statistik/Vorlesung/03 Tests.pdf"
TEXT = {
    EXAM: {1: "Aufgabe 1.1: Welcher Test vergleicht zwei Mittelwerte bei unbekannter Varianz? (2 Punkte)\n"
              "A) t-Test\nB) Chi-Quadrat-Test\nC) Vorzeichentest",
           2: "Aufgabe 1.2: Berechnen Sie den Erwartungswert einer Gleichverteilung auf [0, 10]."},
    SOLUTION: {1: "Lösung 1.1: Antwort A, der t-Test vergleicht zwei Mittelwerte bei unbekannter Varianz.",
               2: "Lösung 1.2: Der Erwartungswert beträgt fünf."},
    SLIDES: {1: "Ein Test zur Irrtumswahrscheinlichkeit alpha lehnt die Nullhypothese ab, wenn der p-Wert kleiner "
                "als alpha ist.",
             2: "Die Macht eines Tests ist die Wahrscheinlichkeit, eine falsche Nullhypothese zu verwerfen."},
}


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    core.save_config({**core.load_config(), "features": {"reader": {"enabled": True}}})
    for relative in TEXT:
        path = core.MIRROR_DIR / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        writer = PdfWriter()
        for _ in range(2):
            writer.add_blank_page(width=200, height=200)
        writer.write(path)

    def ensure(path, relative, **kwargs):
        return "\n".join(f"## Seite {n}\n{t}\n" for n, t in TEXT[relative].items()), "text"

    monkeypatch.setattr(markdown_docs, "ensure", ensure)


def fake(monkeypatch, tasks=None, keys=None, slides=None):
    calls = []

    def complete(provider, system, prompt, schema=None, model=None):
        calls.append({"schema": schema, "prompt": prompt})
        if schema is importer.TASKS_SCHEMA:
            return {"aufgaben": tasks or []}
        if schema is importer.KEYS_SCHEMA:
            return {"loesungen": keys or []}
        return {"aufgaben": slides or []}

    monkeypatch.setattr(ai, "complete", complete)
    return calls


def post(**body):
    return TestClient(app).post("/api/reader/aufgaben-import?kurs=Statistik", headers=AUTH, json=body)


GOOD = {"nummer": "1.1", "seite": 1, "optionen": ["t-Test", "Chi-Quadrat-Test", "Vorzeichentest"], "punkte": 2,
        "frage": "Welcher Test vergleicht zwei Mittelwerte bei unbekannter Varianz?", "thema": "Tests"}
FREE = {"nummer": "1.2", "seite": 2, "optionen": [], "punkte": 0, "thema": "",
        "frage": "Berechnen Sie den Erwartungswert einer Gleichverteilung auf [0, 10]."}
INVENTED = {"nummer": "1.3", "seite": 2, "optionen": [], "punkte": 0, "thema": "",
            "frage": "Beweisen Sie den zentralen Grenzwertsatz für abhängige Zufallsvariablen."}


def test_import_tasks_verifies_text_and_quotes(monkeypatch):
    calls = fake(monkeypatch, tasks=[GOOD, FREE, INVENTED], keys=[
        {"nummer": "1.1", "richtig": [0], "seite": 1, "loesungsweg": "t-Test.",
         "zitat": "Lösung 1.1: Antwort A, der t-Test vergleicht zwei Mittelwerte bei unbekannter Varianz."},
        {"nummer": "1.2", "richtig": [0], "seite": 2, "loesungsweg": "x", "zitat": "Das steht nirgends im Dokument."}])
    answer = post(pfad=EXAM, modus="aufgaben")  # Lösungs-PDF wird neben der Klausur gefunden
    assert answer.status_code == 200, answer.text
    result = answer.json()
    assert result["loesung"] == SOLUTION
    assert (result["aufgaben"], result["belegt"], result["verworfen"]) == (2, 1, 1)
    assert result["altklausuren"][0]["belegt"] == 1 and "ki" not in result["altklausuren"][0]
    pool = past_exams.get(DATA, "Statistik", result["id"])["pool"]
    assert [t["typ"] for t in pool] == ["einfachwahl", "freitext"]
    assert pool[0]["loesung"]["pruefung"] == "belegt" and pool[0]["loesung"]["beleg"]["pfad"] == SOLUTION
    assert pool[0]["themen"] == [{"thema_id": "Tests", "von": "ki", "status": "vorschlag"}]
    assert pool[1]["loesung"] is None  # offene Aufgabe bleibt unbewertet
    assert [c["schema"] for c in calls].count(importer.KEYS_SCHEMA) == 1
    # Zweiter Import derselben PDF kostet keinen KI-Aufruf
    count = len(calls)
    assert post(pfad=EXAM, modus="aufgaben").json()["schon"] is True and len(calls) == count


def test_quote_copied_from_the_task_is_no_proof(monkeypatch):
    own = "Welcher Test vergleicht zwei Mittelwerte bei unbekannter Varianz?"
    fake(monkeypatch, tasks=[GOOD], keys=[{"nummer": "1.1", "richtig": [1], "seite": 1, "loesungsweg": "x",
                                           "zitat": own}])
    result = post(pfad=EXAM, modus="aufgaben").json()
    assert result["aufgaben"] == 1 and result["belegt"] == 0


def test_import_tasks_without_findings_is_an_error(monkeypatch):
    fake(monkeypatch, tasks=[INVENTED])
    answer = post(pfad=EXAM, modus="aufgaben")
    assert answer.status_code == 400 and "keine Aufgaben" in answer.json()["detail"]


def test_slides_become_marked_ki_exam_outside_radar(monkeypatch):
    quote = "Die Macht eines Tests ist die Wahrscheinlichkeit, eine falsche Nullhypothese zu verwerfen."
    fake(monkeypatch, slides=[
        {"frage": "Was beschreibt die Macht eines Tests?", "seite": 2, "richtig": 1, "zitat": quote,
         "optionen": ["Das Signifikanzniveau", "Die Chance, eine falsche H0 zu verwerfen", "Den p-Wert", "Die Varianz"],
         "erklaerung": "Das ist die Definition."},
        {"frage": "Erfunden?", "seite": 1, "richtig": 0, "zitat": "Der Mond besteht aus grünem Käse und Quark.",
         "optionen": ["a", "b"], "erklaerung": "x"}])
    result = post(pfad=SLIDES, modus="folien", anzahl=5).json()
    assert (result["aufgaben"], result["verworfen"]) == (1, 1)
    assert result["altklausuren"][0]["ki"] is True and result["titel"].startswith("KI-Übung aus Folien")
    exam = past_exams.get(DATA, "Statistik", result["id"])
    task = past_exams.questions(exam)[0]
    assert task["herkunft"] == "folie" and "KI-Übung" in task["quelle"] and task["richtig"] == [1]
    assert exam["pool"][0]["loesung"]["herkunft"] == "folie" and exam["pool"][0]["quelle"]["art"] == "entwurf"
    assert radar.overview(DATA, "Statistik")["gesamt"] == 0
    assert sessions.available(DATA, "Statistik")  # „Heute lernen“ kann sie trotzdem anbieten


def test_slides_ids_count_up_and_long_documents_need_a_range(monkeypatch):
    quote = "Die Macht eines Tests ist die Wahrscheinlichkeit, eine falsche Nullhypothese zu verwerfen."
    item = {"frage": "Was ist die Macht?", "seite": 2, "richtig": 0, "zitat": quote, "optionen": ["A", "B"],
            "erklaerung": "Definition."}
    fake(monkeypatch, slides=[item])
    first = post(pfad=SLIDES, modus="folien").json()["id"]
    second = post(pfad=SLIDES, modus="folien").json()["id"]
    assert first.endswith("-1") and second.endswith("-2")
    monkeypatch.setattr(importer, "FOLIEN_CHARS", 100)
    answer = post(pfad=SLIDES, modus="folien")
    assert answer.status_code == 400 and "Bereich" in answer.json()["detail"]
    assert post(pfad=SLIDES, modus="folien", von=2, bis=2).status_code == 200


def test_input_checks():
    client = TestClient(app)
    assert client.post("/api/reader/aufgaben-import?kurs=Statistik", json={}).status_code == 403
    assert post(pfad="../x.pdf", modus="aufgaben").status_code == 404
    assert post(pfad=EXAM, modus="egal").status_code == 422


def test_coverage_tolerates_symbol_noise():
    source = importer.grams("Sei X ~ N(μ, σ²). Berechnen Sie P(X > 3) für μ = 2.")
    assert importer.coverage("Sei X ~ N(μ,σ²).  Berechnen Sie\nP(X>3) für μ=2", source) > 0.95
    assert importer.coverage("Etwas völlig anderes über Bilanzen", source) < 0.3


def test_answer_table_gives_keys_without_ai(monkeypatch):
    tasks = [{"nummer": n, "optionen": ["w", "x", "y", "z"], "frage": "f"} for n in ("1.1", "1.2", "1.3", "1.4")]
    table = {1: "– Musterlösung –\nAufgabe Version A Version B\n1.1 C C\n1.2 B D\n1.3 Gestrichen Gestrichen\n"
                "2.1 3 5\n1.4 A A"}
    monkeypatch.setattr(ai, "complete", lambda *a, **k: {"loesungen": []})
    keys = importer.extract_keys(tasks, table, "claude", None, "Klausur_2021_T1_A")
    assert {n: k["richtig"] for n, k in keys.items()} == {"1.1": [2], "1.2": [1], "1.4": [0]}
    assert keys["1.1"]["erklaerung_von"] == "quelle" and keys["1.1"]["seite"] == 1
    assert importer.table_keys(tasks, table, "Klausur_2021_T1_B")["1.2"]["richtig"] == [3]
    assert "1.2" not in importer.table_keys(tasks, table, "Klausur_2021_T1")  # Version unbekannt: nicht raten


def test_answer_table_needs_rows_and_no_contradiction():
    tasks = [{"nummer": n, "optionen": ["w", "x"], "frage": "f"} for n in ("1", "2", "3")]
    assert importer.table_keys(tasks, {1: "1 A\n2 B"}) == {}  # zwei Zeilen sind noch keine Tabelle
    assert set(importer.table_keys(tasks, {1: "1 A\n2 B\n3 A", 2: "1 B\n2 B\n3 A"})) == {"2", "3"}
    assert "3" not in importer.table_keys(tasks, {1: "1 A\n2 B\n3 D"})  # Option D gibt es nicht


CASE = ("Die Firma Muster produziert Fahrräder in drei Werken und möchte ihre Fertigung prüfen, weil die "
        "Ausschussquote zuletzt gestiegen ist.")
PARTS = {1: "Aufgabe 4\n" + CASE, 2: "4.1 Nennen Sie zwei mögliche Ursachen für den Ausschuss.",
         3: "4.2 Beurteilen Sie eine Schließung des kleinsten Werks."}


def part(number, page, text, intro="F"):
    return {"nummer": number, "seite": page, "vorspann": intro, "frage": text, "optionen": [], "punkte": 0, "thema": ""}


def test_shared_case_text_from_an_earlier_page_becomes_a_group(monkeypatch):
    monkeypatch.setitem(TEXT, EXAM, PARTS)
    with (core.MIRROR_DIR / EXAM).open("wb") as file:
        writer = PdfWriter()
        for _ in range(3):
            writer.add_blank_page(width=200, height=200)
        writer.write(file)
    tasks = [part("4.1", 2, PARTS[2][4:]), part("4.2", 3, PARTS[3][4:]), part("4.3", 3, PARTS[3][4:], "erfunden")]
    monkeypatch.setattr(ai, "complete", lambda p, s, prompt, schema=None, model=None: {
        "vorspanne": [{"kennung": "F", "seite": 1, "text": CASE},
                      {"kennung": "erfunden", "seite": 1, "text": "Ein Text, der nirgends in der Klausur steht."}],
        "aufgaben": tasks})
    result = post(pfad=EXAM, modus="aufgaben").json()
    assert (result["aufgaben"], result["verworfen"]) == (2, 1)
    exam = past_exams.get(DATA, "Statistik", result["id"])
    assert len(exam["gruppen"]) == 1 and exam["gruppen"][0]["seiten"] == [1]
    shown = past_exams.questions(exam)[1]
    assert shown["gruppe"]["kontext"] == CASE and "Schließung" in shown["frage"] and shown["seiten"] == [1, 3]


def test_later_chunks_see_the_pages_before(monkeypatch):
    monkeypatch.setattr(importer, "CHUNK_CHARS", 60)
    group, material = importer.chunks(PARTS)[-1]
    assert group == [3] and '<seite n="1" nur_kontext="ja">' in material
    monkeypatch.setattr(importer, "BEFORE_CHARS", 10)
    assert '<seite n="1"' not in importer.chunks(PARTS)[-1][1]
