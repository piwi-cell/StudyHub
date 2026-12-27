"""Probeklausuren mit Fällen, Punkteschema, Zweitlösung und Kursprofilen (H74). Kein echter KI-Aufruf."""

import asyncio
import copy
import json

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import ai
import core
import mcp_server
from app import app
from features.reader import calc, exam_layout, grading, learning, logic, mock_exam, profiles, resume, solution_check

AUTH = {"x-app-token": "test-token"}
DATA = core.APP_DIR / "reader"
COURSE = "Introduction to Financial Accounting"
EXAM = f"{COURSE}/Mock.pdf"
LAYOUT = {
    "minuten": 30, "punkte": 15,
    "abschnitte": [{"titel": "Quiz", "format": "gemischt", "anzahl": 2, "punkte": 5},
                   {"titel": "Cases", "format": "fall", "anzahl": 1, "punkte": 10}],
    "belege": [{"art": "mock-examen", "pfad": EXAM, "nachweis": "Deckblatt.",
                "belegt": ["dauer", "punkte", "abschnitte"]}],
}
DRAFT = {
    "revision": 1, "titel": "Mock A",
    "gruppen": [{"id": "nova", "titel": "Nova Ltd.", "kontext": "Nova sells lamps.",
                 "tabellen": [{"spalten": ["Item", "EUR"], "zeilen": [["Revenue", "1000"], ["Costs", "600"]]}]}],
    "aufgaben": [
        {"abschnitt": "Quiz", "nummer": "1", "frage": "Which is an asset?", "optionen": ["Cash", "Loan"],
         "richtig": [0], "loesung": "Cash.", "punkte": 2},
        {"abschnitt": "Quiz", "nummer": "2", "frage": "Price?", "loesung": "10 * 120.", "punkte": 3,
         "zahl": {"wert": 1200, "toleranz": 0, "einheit": "EUR"}},
        {"abschnitt": "Cases", "gruppe_id": "nova", "nummer": "3a", "frage": "Compute profit.", "loesung": "400",
         "punkte": 4, "themen": ["Income Statement"],
         "punkteschema": [{"schritt": "Subtract costs", "punkte": 2}, {"schritt": "Result 400", "punkte": 2}],
         "rechnungen": [{"name": "profit", "bezeichnung": "Profit", "ausdruck": "1000 - 600", "wert": 400,
                         "ergebnis": True}]},
        {"abschnitt": "Cases", "gruppe_id": "nova", "nummer": "3b", "frage": "Compute the margin and comment.",
         "loesung": "40 %, solide.", "punkte": 6,
         "punkteschema": [{"schritt": "Margin", "punkte": 4}, {"schritt": "Comment", "punkte": 2}],
         "rechnungen": [{"name": "margin", "bezeichnung": "Margin", "ausdruck": "profit / 1000 * 100", "wert": 40,
                         "einheit": "%", "ergebnis": True}],
         "pruefungen": [{"bezeichnung": "Umsatz", "links": "profit + 600", "rechts": "1000"}]},
    ],
}


@pytest.fixture
def client():
    core.save_config({**core.load_config(), "features": {"reader": {"enabled": True}}})
    source = core.MIRROR_DIR / EXAM
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"%PDF-1.4 test")
    client = TestClient(app)
    saved = client.put(_url("klausurlayout"), headers=AUTH, json={"revision": 0, "layout": LAYOUT})
    assert saved.status_code == 200, saved.text
    return client


def _url(path: str, **extra) -> str:
    return f"/api/reader/{path}?kurs={COURSE}" + "".join(f"&{k}={v}" for k, v in extra.items())


def _save(client, draft=DRAFT):
    return client.put(_url("klausurentwurf"), headers=AUTH, json=draft)


def _changed(change) -> dict:
    draft = copy.deepcopy(DRAFT)
    change(draft)
    return draft


def _rated(steps, kind="Rechenfehler", deduction=0, nr=1):
    return {"nr": nr, "schritte": [{"punkte": p, "folgefehler": f, "grund": ""} for p, f in steps], "abzug": deduction,
            "rueckmeldung": "Hinweis", "fehlerart": kind}


@pytest.mark.parametrize(("expression", "expected"), [
    ("(1000 - 600) / 2", 200), ("-2 ** 2", -4), ("round(10 / 3, 2)", 3.33), ("max(a, 7) * 1.5", 15), ("sqrt(16)", 4)])
def test_calc_evaluates_plain_arithmetic(expression, expected):
    assert calc.value(expression, {"a": 10}) == pytest.approx(expected)


@pytest.mark.parametrize("expression", [
    "__import__('os')", "(1).real", "a", "1 / 0", "9 ** 9999", "(-8) ** 0.5", "[1]", "True", "1 +", "10.0 ** 999",
    "round(1, digits=2)", "x" * 400])
def test_calc_rejects_everything_else(expression):
    with pytest.raises(calc.CalcError):
        calc.value(expression)


def test_draft_with_case_starts_with_context_but_without_solutions(client):
    assert _save(client).status_code == 200
    attempt = client.post(_url("probeklausur"), headers=AUTH, json={"layout_revision": 1}).json()["versuch"]
    tasks = attempt["aufgaben"]
    assert [t["punkte"] for t in tasks] == [2, 3, 4, 6] and attempt["gesamtpunkte"] == 15
    assert tasks[2]["gruppe"]["kontext"] == "Nova sells lamps." and tasks[3]["gruppe"] == tasks[2]["gruppe"]
    assert tasks[1]["zahl"] == {"einheit": "EUR"}
    assert tasks[2]["themen"] == [{"thema_id": "Income Statement", "von": "ki", "status": "vorschlag"}]
    for secret in ("punkteschema", "rechnungen", "pruefungen", "loesung", "richtig"):
        assert all(secret not in task for task in tasks)
    assert "Subtract costs" not in json.dumps(attempt)


@pytest.mark.parametrize(("change", "message"), [
    (lambda d: d["aufgaben"][2].update(punkte=5), "Punkteschema"),
    (lambda d: d["aufgaben"][0].update(punkte=1), "ergeben 4 statt 5"),
    (lambda d: d["aufgaben"][0].pop("punkte"), "eigene Punkte"),
    (lambda d: d["aufgaben"][2].update(gruppe_id="weg"), "Unbekannter Fall"),
    (lambda d: d["aufgaben"][2].pop("gruppe_id"), "Falsches Aufgabenformat"),
    (lambda d: d["gruppen"].append({"id": "leer", "kontext": "x"}), "Fall ohne Unterfragen"),
    (lambda d: d["aufgaben"][2]["rechnungen"][0].update(wert=410), "ergibt 400, angegeben sind 410"),
    (lambda d: d["aufgaben"][3]["pruefungen"][0].update(rechts="999"), "1000 ist ungleich 999"),
    (lambda d: d["aufgaben"][3]["rechnungen"][0].update(name="profit"), "doppelt vergeben"),
])
def test_draft_with_inconsistent_points_or_arithmetic_is_rejected(client, change, message):
    response = _save(client, _changed(change))
    assert response.status_code == 400 and message in response.json()["detail"]
    assert client.get(_url("klausurlayout"), headers=AUTH).json()["entwuerfe"] == []


def test_section_needs_exactly_one_kind_of_points():
    for points in ({}, {"punkte": 5, "punkte_pro_aufgabe": 5}):
        with pytest.raises(ValidationError):
            exam_layout.Section(titel="A", format="gemischt", anzahl=1, **points)
    with pytest.raises(ValidationError):
        exam_layout.Section(titel="A", format="fall", anzahl=1, punkte_pro_aufgabe=5)


def test_old_drafts_and_layouts_keep_their_stored_form(tmp_path):
    section = {"titel": "A", "format": "freitext", "anzahl": 1, "punkte_pro_aufgabe": 10}
    task = {"abschnitt": "A", "frage": "?", "optionen": [], "richtig": [], "loesung": "!"}
    layout = exam_layout.Layout.model_validate({**LAYOUT, "punkte": 10, "abschnitte": [section]})
    assert exam_layout._dump_layout(layout)["abschnitte"] == [section]
    assert exam_layout._dump_task(exam_layout.Task.model_validate(task)) == task


@pytest.mark.parametrize(("answer", "right"), [
    ("1.200", True), ("1,200.00 EUR", True), ("1 200", True), ("= 1200€", True), ("1.2", False), ("-1200", False),
    ("1200 oder 1300", False), ("keine Ahnung", False), ("1201", False)])
def test_number_answers_are_compared_without_ai(answer, right):
    task = {"zahl": {"wert": 1200, "toleranz": 0, "einheit": "EUR"}, "loesung": "Weg"}
    assert (grading.number_grade(task, answer)["urteil"] == "richtig") is right


def test_evaluation_awards_partial_points_and_follow_up_errors(client, monkeypatch):
    calls = []

    def complete(provider, system, prompt, schema=None, model=None):
        calls.append(prompt)
        return {"bewertung": [_rated([(2, True), (0, False)]), _rated([(9, True), (1.2, False)], "Anwendung", 0.5, 2)]}

    monkeypatch.setattr(ai, "complete", complete)
    _save(client)
    attempt = client.post(_url("probeklausur"), headers=AUTH, json={"layout_revision": 1}).json()["versuch"]
    done = client.post(_url("probeklausur/auswerten"), headers=AUTH, json={
        "id": attempt["id"], "antworten": ["0", "1200", "1000-600=300", "30 %"]}).json()["versuch"]
    quiz, number, first, second = done["bewertung"]
    assert (quiz["punkte"], number["punkte"]) == (2, 3)
    # Ohne früheren Fehler gibt es keinen Folgefehler, Punkte sind auf das Schema begrenzt und auf halbe gerundet.
    assert first["punkte"] == 2 and first["urteil"] == "teilweise" and "folgefehler_punkte" not in first
    assert second["punkte"] == 4.5 and second["folgefehler_punkte"] == 4 and second["abzug"] == 0.5
    assert second["fehlerart"] == "Anwendung" and second["fehlerart_von"] == "ki"
    assert len(calls) == 1 and "Revenue | 1000" in calls[0] and "Zusätzliche Regeln" in calls[0]
    event = core.load_json(DATA / learning.FILE, {})[COURSE][f"{attempt['id']}-3"]
    assert (event["punkte"], event["max_punkte"], event["fehlerart_von"]) == (4.5, 6, "ki")
    mistakes = logic.mistakes(DATA, course=COURSE)
    assert len(mistakes) == 2 and all("Nova sells lamps." in m["frage"] for m in mistakes)
    learning.correct(DATA, COURSE, attempt["id"], 3, "Format")
    event = core.load_json(DATA / learning.FILE, {})[COURSE][f"{attempt['id']}-3"]
    assert (event["fehlerart"], event["fehlerart_von"]) == ("Format", "manuell")


def test_immediate_feedback_knows_the_earlier_question_of_the_case(client, monkeypatch):
    prompts = []

    def complete(provider, system, prompt, schema=None, model=None):
        prompts.append(prompt)
        steps = [(2, False), (0, False)] if "bezeichnung=\"3a\">\n<frage>" in prompt else [(4, True), (2, False)]
        return {"bewertung": [_rated(steps)]}

    monkeypatch.setattr(ai, "complete", complete)
    _save(client)
    attempt = client.post(_url("probeklausur"), headers=AUTH, json={"layout_revision": 1, "modus": "sofort"}).json()
    ident = attempt["versuch"]["id"]
    for number, answer in ((2, "Gewinn 300"), (3, "30 %, solide")):
        response = client.post(_url("probeklausur/feedback"), headers=AUTH,
                               json={"id": ident, "aufgabe": number, "antwort": answer})
        assert response.status_code == 200, response.text
    grade = response.json()["versuch"]["sofortfeedback"]["3"]
    # Volle Punkte nur über einen Folgefehler: Die Aufgabe bleibt zum Üben in der Fehlerliste.
    assert grade["punkte"] == 6 and grade["urteil"] == "teilweise" and grade["folgefehler_punkte"] == 4
    assert "Gewinn 300" in prompts[1] and "<frueher" in prompts[1] and "<frueher" not in prompts[0]


def test_incomplete_rubric_answer_is_an_error():
    tasks = [{"frage": "?", "loesung": "!", "punkte": 2, "punkteschema": [{"schritt": "a", "punkte": 2}]}]
    for item in ({}, _rated([]), _rated([("viel", False)]), _rated([(float("nan"), False)])):
        with pytest.raises(ai.AIFormatError):
            grading._settle(tasks[0], item, False)


def test_single_tasks_are_graded_in_small_requests(monkeypatch):
    sizes = []

    def complete(provider, system, prompt, schema=None, model=None):
        sizes.append(prompt.count("<antwort>"))
        return {"bewertung": [_rated([(2, False)], "Keine", nr=n) for n in range(sizes[-1], 0, -1)]}

    monkeypatch.setattr(ai, "complete", complete)
    task = {"frage": "?", "loesung": "!", "punkte": 2, "punkteschema": [{"schritt": "a", "punkte": 2}]}
    grades = mock_exam._grade({"aufgaben": [task] * 8, "antworten": ["x"] * 7 + [""]}, "gemma", None)
    assert sizes == [6, 1]
    assert [g["urteil"] for g in grades] == ["richtig"] * 7 + ["offen"] and grades[7]["max_punkte"] == 2


def _solver(values, unclear=""):
    def complete(provider, system, prompt, schema=None, model=None):
        assert "Subtract costs" not in prompt and "solide" not in prompt and "10 * 120" not in prompt
        if "Compute profit." in prompt:
            rows = [([], values[1:2]), ([], values[2:3])]
        else:
            rows = [([0], []), ([], values[:1])]
        return {"loesungen": [{"nr": n, "weg": "Weg", "auswahl": a, "ergebnisse": e, "antwort": "", "unklar": unclear}
                              for n, (a, e) in enumerate(rows, 1)]}
    return complete


def test_independent_solution_marks_deviations_without_leaking_solutions(client, monkeypatch):
    draft_id = _save(client).json()["entwuerfe"][0]["id"]
    monkeypatch.setattr(ai, "complete", _solver([1200, 400, 40.1]))
    checked = client.post(_url("klausurentwurf/pruefen", id=draft_id), headers=AUTH)
    assert checked.status_code == 200, checked.text
    assert checked.json()["entwuerfe"][0]["pruefung"]["stand"] == "bestanden"  # 40.1 liegt im Rundungsspielraum

    monkeypatch.setattr(ai, "complete", _solver([1200, 350, 35], unclear="Steuern?"))
    status = client.post(_url("klausurentwurf/pruefen", id=draft_id), headers=AUTH).json()["entwuerfe"][0]["pruefung"]
    assert status["stand"] == "abweichung" and status["aufgaben"] == ["3a", "3b"] and "1" in status["unklar"]
    assert "350" not in json.dumps(status)
    detail = json.loads(asyncio.run(mcp_server.mcp.call_tool(
        "read_exam_check", {"course": COURSE, "draft_id": draft_id})).content[0].text)
    wrong = [p for p in detail["pruefung"]["punkte"] if p["art"] == "zahl"]
    assert [(p["erwartet"], p["erhalten"]) for p in wrong] == [("400.0", "350"), ("40.0", "35")]

    # Korrigierte Fassung ersetzt den Entwurf in derselben Kachel und ist wieder ungeprüft.
    fixed = _save(client, {**_changed(lambda d: d["aufgaben"][2].update(frage="Compute net profit.")),
                           "ersetzt": draft_id}).json()["entwuerfe"]
    assert [(d["id"], d["pruefung"]) for d in fixed] == [(draft_id, None)]
    assert _save(client, {**DRAFT, "ersetzt": "fehlt"}).status_code == 400


def test_text_answers_are_compared_by_a_second_request(monkeypatch):
    def complete(provider, system, prompt, schema=None, model=None):
        if schema is solution_check.SOLVE_SCHEMA:
            return {"loesungen": [{"nr": 1, "weg": "", "auswahl": [], "ergebnisse": [], "antwort": "B", "unklar": ""}]}
        assert "<a>A</a>" in prompt and "<b>B</b>" in prompt
        # Aufgabe mit zwei Teilen: Das Modell liefert zwei Einträge zur selben Nummer (am Mac beobachtet).
        return {"vergleich": [{"nr": 1, "widerspruch": False, "grund": ""},
                              {"nr": 1, "widerspruch": True, "grund": "Gegenteil"}]}

    monkeypatch.setattr(ai, "complete", complete)
    task = {"frage": "?", "optionen": [], "loesung": "A", "punkte": 2}
    [point] = solution_check._check_group([task], [0], "claude", None)
    assert (point["art"], point["grund"]) == ("text", "Gegenteil")


def test_profiles_match_known_courses_and_fall_back_to_the_general_method():
    assert profiles.for_course("ACC 300 Financial Accounting [1. PG] (HWS 2026)").name.endswith("(ACC 300)")
    assert "MAN 301" in profiles.for_course("Strategic and International Management").name
    assert "GVWL" in profiles.for_course("Grundlagen der Volkswirtschaftslehre").name
    for other in ("Management Accounting", "Analysis", "Quantitative Methoden VL"):
        assert profiles.for_course(other) is None
    unknown = profiles.guide("Analysis")
    assert unknown["kursprofil"] is None and unknown["verfahren"]["ablauf"]
    assert len(profiles.grading_rules("MAN 301")) > len(profiles.grading_rules("Analysis")) > 0


def test_profile_reaches_client_and_course_page(client):
    result = json.loads(asyncio.run(mcp_server.mcp.call_tool(
        "get_exam_profile", {"course": COURSE})).content[0].text)
    assert result["kursprofil"]["aufbau"] and result["verfahren"]["ablauf"]
    page = client.get(_url("probeklausur"), headers=AUTH).json()
    assert page["vorlage"]["profil"]["stand"] == "HWS 2026"


def test_check_and_evaluation_continue_after_a_usage_limit(client, monkeypatch):
    draft_id = _save(client).json()["entwuerfe"][0]["id"]
    solve, calls, blocked = _solver([1200, 400, 40]), [], [True]

    def complete(provider, system, prompt, schema=None, model=None):
        calls.append(prompt)
        if "Compute profit." in prompt and blocked[0]:
            raise ai.AIError("Limit erreicht")
        return solve(provider, system, prompt, schema, model)

    monkeypatch.setattr(ai, "complete", complete)
    monkeypatch.setattr(solution_check, "WORKERS", 1)
    url = _url("klausurentwurf/pruefen", id=draft_id)
    assert client.post(url, headers=AUTH).status_code == 400
    blocked[0] = False
    assert client.post(url, headers=AUTH).status_code == 200
    assert ["Compute profit." in prompt for prompt in calls] == [False, True, True]  # das Quiz nur einmal
    assert core.load_json(DATA / "ki-zwischenstand.json", {}) == {}
    client.post(url, headers=AUTH)
    assert len(calls) == 5  # ein neuer Lauf nach Erfolg fragt wieder alles


def test_invalid_answers_are_repeated_once_and_never_kept(tmp_path, monkeypatch):
    bad, good = {"loesungen": []}, {"loesungen": [{"nr": 1}]}
    answers = iter([bad, bad, bad, good])
    monkeypatch.setattr(ai, "complete", lambda *args: next(answers))

    def ask():
        return resume.Resume(tmp_path).ask("claude", "s", "p", {}, None,
                                           lambda output: resume.by_number(output, "loesungen", 1))

    with pytest.raises(ai.AIFormatError):
        ask()
    assert ask() == [{"nr": 1}]


@pytest.mark.parametrize("items", [
    None, [], [{}], [{"nr": 1}], [{"nr": 1}, {"nr": 1}], [{"nr": 1}, {"nr": 3}], [{"nr": 1}, {"nr": "2"}],
    [{"nr": 1}, {"nr": 2}, {"nr": 2}]])
def test_entries_without_a_clear_number_are_rejected(items):
    with pytest.raises(ai.AIFormatError):
        resume.by_number({"x": items}, "x", 2)
    assert resume.by_number({"x": [{"nr": 2}, {"nr": 1}]}, "x", 2) == [{"nr": 1}, {"nr": 2}]


def test_one_unusable_answer_leaves_only_its_tasks_unchecked(client, monkeypatch):
    draft_id = _save(client).json()["entwuerfe"][0]["id"]
    solve, calls, broken = _solver([1200, 400, 40]), [], [True]

    def complete(provider, system, prompt, schema=None, model=None):
        calls.append(prompt)
        if "Compute profit." in prompt and broken[0]:
            return {"loesungen": []}
        return solve(provider, system, prompt, schema, model)

    monkeypatch.setattr(ai, "complete", complete)
    url = _url("klausurentwurf/pruefen", id=draft_id)
    status = client.post(url, headers=AUTH).json()["entwuerfe"][0]["pruefung"]
    assert (status["stand"], status["ungeprueft"], status["aufgaben"]) == ("unvollstaendig", ["3a", "3b"], [])
    broken[0] = False
    assert client.post(url, headers=AUTH).json()["entwuerfe"][0]["pruefung"]["stand"] == "bestanden"
    assert len(calls) == 4  # Quiz einmal, Fall zweimal ungültig, dann nur der Fall noch einmal
