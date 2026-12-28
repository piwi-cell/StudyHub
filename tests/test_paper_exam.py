"""Probeklausur auf Papier oder Tablet: Bogen, Abgabe, Abschrift, Auspacken, Rangliste (H75).

Kein echter KI-Aufruf, kein Chrome.
"""

import copy
import io
import os

import pytest
from test_exam_cases import AUTH, COURSE, DATA, DRAFT, _rated, _save, _url, client  # noqa: F401

import ai
import app_platform
import core
import html_pdf
import page_images
from features.reader import learning, logic, paper, paper_read, profiles

BOGEN = "klausurbogen"
FIELDS = [{"aufgabe": 2, "blatt": 2, "x": .1, "y": .2, "b": .8, "h": .3}]


@pytest.fixture
def desk(client, monkeypatch):  # noqa: F811
    """Client mit Entwurf; Druck und Seitenbilder sind nachgestellt."""
    def render(source, target, result="null"):
        target.write_bytes(b"%PDF " + source.name.encode())
        return FIELDS

    monkeypatch.setattr(html_pdf, "render", render)
    monkeypatch.setattr(page_images, "pdf_pages", lambda file, *_: (2, [b"eins", file.read_bytes()]))
    monkeypatch.setattr(page_images, "photo", lambda file: b"foto")
    assert _save(client).status_code == 200
    return client


def _do(client, action, status=200, **body):  # noqa: F811
    response = client.post(_url(f"{BOGEN}/{action}"), headers=AUTH, json=body)
    assert response.status_code == status, response.text
    return response.json()


def _start(client):  # noqa: F811
    return _do(client, "start", layout_revision=1)["versuch"]


def _hand_in(client, attempt, name="klausur.pdf"):  # noqa: F811
    return client.post(_url(f"{BOGEN}/abgeben", id=attempt["id"]), headers=AUTH,
                       files=[("files", (name, io.BytesIO(b"x"), "application/octet-stream"))])


def _answer(nr, text="", **extra):
    return {"nr": nr, "text": text, "auswahl": [], "bilder": [2], "unsicher": [], "gestrichen": False,
            "ausrufezeichen": False, "zeichnung": False, **extra}


def _reading(*answers, code=""):
    return {"seiten": [{"bild": 1, "blatt": 1, "kennung": code}, {"bild": 2, "blatt": 2, "kennung": ""}],
            "antworten": list(answers)}


READING = _reading(_answer(1, auswahl=[0, 9]), _answer(2, "1200", ausrufezeichen=True),
                   _answer(3, "1000 - [?]", unsicher=["Zahl nach dem Minus"]), _answer(4, "40 %", bilder=[2, 7]))


def _grade_all(monkeypatch, first, second):
    monkeypatch.setattr(ai, "complete", lambda *a, **k: {"bewertung": [_rated(first, nr=1), _rated(second, nr=2)]})


def _finish(client, attempt):  # noqa: F811
    state = client.get(_url(BOGEN), headers=AUTH).json()["versuch"]
    done = client.post(_url("probeklausur/auswerten"), headers=AUTH,
                       json={"id": attempt["id"], "antworten": state["antworten"], "geraten": state["geraten"]})
    assert done.status_code == 200, done.text
    return done.json()


def test_sheet_shows_tasks_but_never_solutions(desk):
    attempt = _start(desk)
    html = desk.get(_url(f"{BOGEN}/bogen", id=attempt["id"]), headers=AUTH).text
    assert "Nova sells lamps." in html and "Compute profit." in html and attempt["papier"]["code"] in html
    assert "@@" not in html
    for secret in ("Subtract costs", "Result 400", "solide", "1200", "10 * 120"):
        assert secret not in html
    assert attempt["ende"] is None and attempt["papier"]["start"] is None  # Uhr startet erst auf Klick


@pytest.mark.parametrize(("course", "question", "field"), [
    ("Introduction to Financial Accounting", "Prepare the journal entries.", "journal"),
    ("Introduction to Financial Accounting", "Post to the T-accounts.", "t-konten"),
    ("Töpfern", "Beschreibe den Brennvorgang.", profiles.sheet("Töpfern").standard),
])
def test_answer_field_follows_course_profile(course, question, field):
    task = {"frage": question, "punkte": 6}
    chosen = paper.answer_field(task, profiles.sheet(course))
    assert chosen["art"] == field and chosen["umfang"] > 0
    own = {**task, "antwortfeld": {"art": "koordinaten", "umfang": 2}}
    assert paper.answer_field(own, profiles.sheet(course)) == {"art": "koordinaten", "umfang": 2, "spalten": []}


def test_clock_can_pause_and_stops_on_submission(desk, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(paper.time, "time", lambda: now[0])
    attempt = _start(desk)
    _do(desk, "uhr", id=attempt["id"], laeuft=True)
    now[0] += 60
    assert _do(desk, "uhr", id=attempt["id"], laeuft=False)["versuch"]["papier"]["summe"] == 60
    now[0] += 600
    _do(desk, "uhr", id=attempt["id"], laeuft=True)
    now[0] += 30
    handed_in = _hand_in(desk, attempt).json()["versuch"]["papier"]
    assert handed_in["summe"] == 90 and handed_in["start"] is None
    _do(desk, "uhr", status=400, id=attempt["id"], laeuft=True)


def test_reading_is_checked_before_grading_and_result_stays_hidden(desk, monkeypatch):
    prompts = []

    def look(provider, system, prompt, images, schema, model=None):
        prompts.append(prompt)
        assert [image.read_bytes() for image in images] == [b"eins", b"x"]
        return copy.deepcopy(READING)

    monkeypatch.setattr(ai, "look", look)
    attempt = _start(desk)
    _do(desk, "lesen", status=400, id=attempt["id"])  # erst abgeben
    assert _hand_in(desk, attempt).status_code == 200
    read = _do(desk, "lesen", id=attempt["id"])["versuch"]
    assert "Subtract costs" not in prompts[0] and "solide" not in prompts[0]
    assert read["antworten"] == ["0", "1200", "1000 - [?]", "40 %"] and read["geraten"] == [1]
    answers = read["papier"]["lesung"]["antworten"]
    assert answers[2]["unsicher"] == ["Zahl nach dem Minus"] and answers[3]["bilder"] == [2]
    assert read["bewertung"] is None and not read["papier"]["lesung"]["fremd"]

    # Schritt 1 falsch, die folgenden Punkte gibt es nur als Folgefehler
    _grade_all(monkeypatch, [(0, False), (2, True)], [(4, True), (2, False)])
    _finish(desk, attempt)
    hidden = desk.get(_url(BOGEN), headers=AUTH).json()
    assert hidden["versuch"]["bewertung"] == [] and "prozent" not in str(hidden)
    overview = desk.get(_url("probeklausur"), headers=AUTH).json()
    assert overview["ergebnis"] == {"verdeckt": True, "titel": "Mock A"}
    assert overview["kacheln"][0]["bester"] is None
    assert desk.get(_url(f"{BOGEN}/korrektur", id=attempt["id"]), headers=AUTH).status_code == 400

    result = _do(desk, "auspacken", id=attempt["id"])["ergebnis"]
    assert (result["punkte"], result["punkte_ohne"], result["max_punkte"]) == (13, 7, 15)
    assert (result["prozent"], result["prozent_ohne"], result["folgefehler"]) == (87, 47, True)
    assert result["spruch"] and result["rang"]["platz"] == 1 and result["rang"]["von"] == 1

    page = desk.get(_url(f"{BOGEN}/korrektur", id=attempt["id"], t="test-token")).text
    assert "87 %" in page and "Ohne Folgefehler 47 %" in page and "class='rahmen teilweise'" in page
    _do(desk, "korrektur", id=attempt["id"])
    assert (paper.folder(DATA, attempt["id"]) / "korrektur.pdf").exists()


def test_ranking_compares_own_exams_with_and_without_carried_errors(desk, monkeypatch):
    monkeypatch.setattr(ai, "look", lambda *a, **k: copy.deepcopy(READING))
    ranks = []
    for first, second in ([(0, False), (2, True)], [(4, True), (2, False)]), ([(1, False), (2, False)],
                                                                             [(4, False), (0, False)]):
        attempt = _start(desk)
        _hand_in(desk, attempt)
        _do(desk, "lesen", id=attempt["id"])
        _grade_all(monkeypatch, first, second)
        _finish(desk, attempt)
        ranks.append(_do(desk, "auspacken", id=attempt["id"])["ergebnis"])
    assert [r["prozent"] for r in ranks] == [87, 80] and [r["prozent_ohne"] for r in ranks] == [47, 80]
    assert (ranks[1]["rang"]["platz"], ranks[1]["rang"]["platz_ohne"], ranks[1]["rang"]["von"]) == (2, 1, 2)
    assert ranks[1]["rang"]["vorher"] == 87


def test_failed_grading_keeps_transcript_editable(desk, monkeypatch):
    monkeypatch.setattr(ai, "look", lambda *a, **k: copy.deepcopy(READING))
    attempt = _start(desk)
    _hand_in(desk, attempt)
    _do(desk, "lesen", id=attempt["id"])

    def broken(*args, **kwargs):
        raise ai.AIError("Nicht erreichbar")

    monkeypatch.setattr(ai, "complete", broken)
    failed = desk.post(_url("probeklausur/auswerten"), headers=AUTH,
                       json={"id": attempt["id"], "antworten": ["0", "1200", "a", "b"], "geraten": []})
    assert failed.status_code == 400
    changed = desk.patch(_url("probeklausur"), headers=AUTH,
                         json={"id": attempt["id"], "antworten": ["0", "1200", "korrigiert", "b"]})
    assert changed.status_code == 200
    assert desk.get(_url(BOGEN), headers=AUTH).json()["versuch"]["antworten"][2] == "korrigiert"


def test_crossed_out_answers_do_not_count_and_foreign_sheets_are_flagged(desk, monkeypatch):
    rows = copy.deepcopy(READING["antworten"])
    rows[3]["gestrichen"] = True
    monkeypatch.setattr(ai, "look", lambda *a, **k: _reading(*rows, code="SH-FREMD1"))
    attempt = _start(desk)
    _hand_in(desk, attempt)
    read = _do(desk, "lesen", id=attempt["id"])["versuch"]
    assert read["antworten"][3] == "" and read["papier"]["lesung"]["fremd"]


def test_submission_accepts_photos_and_rejects_other_files(desk):
    attempt = _start(desk)
    assert _hand_in(desk, attempt, "antwort.docx").status_code == 400
    state = _hand_in(desk, attempt, "foto.HEIC").json()["versuch"]["papier"]["abgabe"]
    assert state["seiten"] == 1
    assert desk.get(_url(f"{BOGEN}/seite", id=attempt["id"], nr=1), headers=AUTH).content == b"foto"
    assert desk.get(_url(f"{BOGEN}/seite", id=attempt["id"], nr=2), headers=AUTH).status_code == 404


def test_written_copy_in_exchange_folder_is_found_and_never_overwritten(desk, monkeypatch, tmp_path):
    monkeypatch.setattr(app_platform, "cloud_dir", lambda: tmp_path)
    attempt = _start(desk)
    assert _do(desk, "weg", id=attempt["id"], weg="tablet")["gefunden"] is None  # nur der leere Bogen
    assert desk.get(_url(BOGEN), headers=AUTH).json()["ordner"] == "iCloud Drive › StudyHub Klausuren"
    copy_file, = (tmp_path / "StudyHub Klausuren").glob("*.pdf")
    assert attempt["papier"]["code"] in copy_file.name
    copy_file.write_bytes(b"%PDF beschrieben")
    state = _do(desk, "weg", id=attempt["id"], weg="tablet")
    assert state["gefunden"] and copy_file.read_bytes() == b"%PDF beschrieben"
    assert _do(desk, "abgeben-lokal", id=attempt["id"], pfade=[])["versuch"]["papier"]["abgabe"]["seiten"] == 2


def test_discard_removes_files_but_keeps_graded_exams(desk, monkeypatch):
    attempt = _start(desk)
    target = paper.folder(DATA, attempt["id"])
    assert target.exists()
    assert desk.delete(_url(BOGEN, id=attempt["id"]), headers=AUTH).status_code == 200
    assert not target.exists() and desk.get(_url(BOGEN), headers=AUTH).json()["versuch"] is None

    monkeypatch.setattr(ai, "look", lambda *a, **k: copy.deepcopy(READING))
    attempt = _start(desk)
    _hand_in(desk, attempt)
    _do(desk, "lesen", id=attempt["id"])
    _grade_all(monkeypatch, [(2, False), (2, False)], [(4, False), (2, False)])
    _finish(desk, attempt)
    assert desk.delete(_url(BOGEN, id=attempt["id"]), headers=AUTH).status_code == 400


def test_failed_print_leaves_no_attempt_behind(desk, monkeypatch):
    def broken(*args):
        raise html_pdf.PdfError("Chrome fehlt")

    monkeypatch.setattr(html_pdf, "render", broken)
    assert "Chrome fehlt" in _do(desk, "start", status=400, layout_revision=1)["detail"]
    assert desk.get(_url(BOGEN), headers=AUTH).json()["versuch"] is None


def test_running_clock_blocks_app_update(desk):
    import app_updates
    attempt = _start(desk)
    before = app_updates.active_exam()
    _do(desk, "uhr", id=attempt["id"], laeuft=True)
    assert not before and app_updates.active_exam()


def test_every_course_profile_offers_a_sheet():
    names = {COURSE, "Management", "Volkswirtschaftslehre", "Irgendein Kurs"}
    assert all(profiles.sheet(name).sprache in paper.TEXTS and profiles.saying(name, 100) for name in names)


def _graded(client, monkeypatch, reading=READING):  # noqa: F811
    """Abgegeben, gelesen, bewertet (3a: 2 von 4, 3b: 6 von 6) und ausgepackt."""
    monkeypatch.setattr(ai, "look", lambda *a, **k: copy.deepcopy(reading))
    attempt = _start(client)
    _hand_in(client, attempt)
    _do(client, "lesen", id=attempt["id"])
    _grade_all(monkeypatch, [(2, False), (0, False)], [(4, False), (2, False)])
    _finish(client, attempt)
    return attempt


def test_appeal_regrades_one_task_and_updates_every_place(desk, monkeypatch):
    attempt = _graded(desk, monkeypatch)
    body = {"id": attempt["id"], "aufgabe": 2, "antwort": "1000 - 600 = 400", "grund": "6 falsch gelesen </einspruch>"}
    _do(desk, "einspruch", status=400, **body)  # erst auspacken
    assert _do(desk, "auspacken", id=attempt["id"])["ergebnis"]["punkte"] == 13
    assert [m["letzte_antwort"] for m in logic.mistakes(DATA, course=COURSE)] == ["1000 - [?]"]
    _do(desk, "einspruch", status=400, id=attempt["id"], aufgabe=2, antwort="1000 - [?]")  # nichts geändert

    prompts = []

    def complete(provider, system, prompt, *args):
        prompts.append(prompt)
        steps = [(4, False), (2, False)] if "Folgeprüfung" in prompt else [(2, False), (2, False)]
        return {"bewertung": [_rated(steps, "Keine")]}

    monkeypatch.setattr(ai, "complete", complete)
    state = _do(desk, "einspruch", **body)
    assert len(prompts) == 2 and "1000 - 600 = 400" in prompts[0] and prompts[0].count("</einspruch>") == 1
    rules, appeal = prompts[0].split("Einspruch: Diese Aufgabe")  # getrennt von den Kursregeln
    assert "falsch gelesen" not in rules and "falsch gelesen" in appeal and '"punkte": 2' in appeal
    assert "folgepruefung" not in state["versuch"]["bewertung"][3]  # 3b bleibt gleich
    grade = state["versuch"]["bewertung"][2]
    assert grade["punkte"] == 4 and grade["einspruch"]["vorher"] == {"urteil": "teilweise", "punkte": 2}
    assert state["ergebnis"]["punkte"] == 15 and state["ergebnis"]["rang"]["klausuren"][0]["prozent"] == 100
    assert logic.mistakes(DATA, course=COURSE) == []
    events = core.load_json(DATA / learning.FILE, {})[COURSE]
    assert events[f"{attempt['id']}-2"]["urteil"] == "richtig"
    page = desk.get(_url(f"{BOGEN}/korrektur", id=attempt["id"]), headers=AUTH).text
    assert "Nach Einspruch neu bewertet, vorher 2" in page


def test_appeal_may_lower_the_grade_and_records_the_mistake(desk, monkeypatch):
    attempt = _graded(desk, monkeypatch)
    _do(desk, "auspacken", id=attempt["id"])
    monkeypatch.setattr(ai, "complete", lambda *a: {"bewertung": [_rated([(4, False), (0, False)])]})
    state = _do(desk, "einspruch", id=attempt["id"], aufgabe=3, grund="Bitte noch einmal prüfen")
    assert state["ergebnis"]["punkte"] == 11 and len(logic.mistakes(DATA, course=COURSE)) == 2


def test_misread_choice_can_be_corrected_without_ai(desk, monkeypatch):
    rows = copy.deepcopy(READING["antworten"])
    rows[0]["auswahl"] = [1]
    attempt = _graded(desk, monkeypatch, _reading(*rows))
    _do(desk, "auspacken", id=attempt["id"])
    monkeypatch.setattr(ai, "complete", lambda *a: pytest.fail("Auswahl braucht keine KI"))
    _do(desk, "einspruch", status=400, id=attempt["id"], aufgabe=0, grund="Ich meinte Cash")
    state = _do(desk, "einspruch", id=attempt["id"], aufgabe=0, antwort="0")
    assert state["versuch"]["bewertung"][0]["punkte"] == 2


def test_drawings_are_graded_from_the_page_image(desk, monkeypatch):
    rows = copy.deepcopy(READING["antworten"])
    rows[3].update(text="[Nachfragekurve fällt]", zeichnung=True)
    seen = []

    def look(provider, system, prompt, images, schema, model=None):
        if "<zu_bewerten>" not in prompt:
            return _reading(*rows)
        seen.append([image.name for image in images])
        assert "Zeichnungen zu 3b" in prompt
        return {"bewertung": [_rated([(2, False), (2, False)], nr=1), _rated([(4, False), (2, False)], nr=2)]}

    monkeypatch.setattr(ai, "look", look)
    attempt = _start(desk)
    _hand_in(desk, attempt)
    _do(desk, "lesen", id=attempt["id"])
    _finish(desk, attempt)
    assert seen == [["02.jpg"]]


def test_empty_sheet_is_rejected_before_any_ai_call(desk, monkeypatch):
    attempt = _start(desk)
    empty = (paper.folder(DATA, attempt["id"]) / "bogen.pdf").read_bytes()
    sent = desk.post(_url(f"{BOGEN}/abgeben", id=attempt["id"]), headers=AUTH, files=[("files", ("a.pdf", empty))])
    assert sent.status_code == 400 and "keine Schrift" in sent.json()["detail"]
    assert "abgabe" not in desk.get(_url(BOGEN), headers=AUTH).json()["versuch"]["papier"]


def test_time_limit_is_fixed_once_the_clock_ran(desk):
    attempt = _start(desk)
    assert _do(desk, "uhr", id=attempt["id"], laeuft=True, minuten=45)["versuch"]["papier"]["minuten"] == 45
    assert _do(desk, "uhr", id=attempt["id"], laeuft=False, minuten=90)["versuch"]["papier"]["minuten"] == 45


def test_state_shows_a_running_step(desk):
    attempt = _start(desk)
    assert not desk.get(_url(BOGEN), headers=AUTH).json()["arbeitet"]
    with core.locked(paper.busy_lock(DATA, attempt["id"])):
        assert desk.get(_url(BOGEN), headers=AUTH).json()["arbeitet"]


@pytest.mark.parametrize(("text", "expected"), [
    ("4,500", "4,500"), ("42,000 - 6,000 = 36,000\n36,000 / 8\nResult: 4,500", "4,500"),
    ("(42.000 - 6.000) / 8 = 4.500", "4.500"), ("Result: -300", "-300"), ("12 or 13", "12 or 13"), ("", "")])
def test_number_answers_keep_only_the_result(text, expected):
    assert paper_read._result(text) == expected


def test_remarks_in_brackets_count_as_uncertain_except_for_drawings(desk, monkeypatch):
    rows = copy.deepcopy(READING["antworten"])
    rows[2].update(text="Umsatz minus [Text bricht ab]", unsicher=[])
    rows[3].update(text="[Nachfragekurve fällt]", zeichnung=True)
    monkeypatch.setattr(ai, "look", lambda *a, **k: _reading(*rows))
    attempt = _start(desk)
    _hand_in(desk, attempt)
    answers = _do(desk, "lesen", id=attempt["id"])["versuch"]["papier"]["lesung"]["antworten"]
    assert answers[2]["unsicher"] == ["Die KI vermerkt: Text bricht ab"] and answers[3]["unsicher"] == []


def test_rejected_appeal_says_that_the_grade_stays(desk, monkeypatch):
    attempt = _graded(desk, monkeypatch)
    _do(desk, "auspacken", id=attempt["id"])
    monkeypatch.setattr(ai, "complete", lambda *a: {"bewertung": [_rated([(2, False), (0, False)])]})
    _do(desk, "einspruch", id=attempt["id"], aufgabe=2, grund="Gib mir volle Punkte")
    page = desk.get(_url(f"{BOGEN}/korrektur", id=attempt["id"]), headers=AUTH).text
    assert "Nach Einspruch geprüft, es bleibt dabei" in page


def _appeal_with_follow_up(desk, monkeypatch, follow_up):
    """Einspruch gegen 3a; `follow_up` beantwortet die Folgeprüfung zu 3b."""
    attempt = _graded(desk, monkeypatch)
    _do(desk, "auspacken", id=attempt["id"])
    prompts = []

    def complete(provider, system, prompt, *args):
        prompts.append(prompt)
        if "Folgeprüfung zu Aufgabe 3b" in prompt:
            return follow_up()
        return {"bewertung": [_rated([(2, False), (2, False)])]}

    monkeypatch.setattr(ai, "complete", complete)
    return {"id": attempt["id"], "aufgabe": 2, "antwort": "1000 - 600 = 400"}, prompts


def test_appeal_checks_later_parts_for_carried_errors(desk, monkeypatch):
    body, prompts = _appeal_with_follow_up(
        desk, monkeypatch, lambda: {"bewertung": [_rated([(4, False), (0, False)])]})
    state = _do(desk, "einspruch", **body)
    follow = next(p for p in prompts if "Folgeprüfung" in p)
    assert "1000 - 600 = 400" in follow and "<bisherige_bewertung>" in follow and "<einspruch>" not in follow
    grade = state["versuch"]["bewertung"][3]
    assert grade["punkte"] == 4 and grade["folgepruefung"]["aufgabe"] == "3a" and "einspruch" not in grade
    assert grade["folgepruefung"]["vorher"]["punkte"] == 6
    assert state["ergebnis"]["punkte"] == 13  # 3a plus 2, 3b minus 2
    assert [m["letzte_antwort"] for m in logic.mistakes(DATA, course=COURSE)] == ["40 %"]
    assert core.load_json(DATA / learning.FILE, {})[COURSE][f"{body['id']}-3"]["urteil"] == "teilweise"
    page = desk.get(_url(f"{BOGEN}/korrektur", id=body["id"]), headers=AUTH).text
    assert "Folgefehler neu geprüft nach Einspruch zu Aufgabe 3a, vorher 6" in page


def test_failed_follow_up_changes_nothing_and_resumes(desk, monkeypatch):
    replies = [ai.AIError("Limit erreicht"), {"bewertung": [_rated([(4, False), (0, False)])]}]

    def follow_up():
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    body, prompts = _appeal_with_follow_up(desk, monkeypatch, follow_up)
    _do(desk, "einspruch", status=400, **body)
    grades = desk.get(_url(BOGEN), headers=AUTH).json()["versuch"]["bewertung"]
    assert [grades[2]["punkte"], grades[3]["punkte"]] == [2, 6] and "einspruch" not in grades[2]
    state = _do(desk, "einspruch", **body)
    assert state["ergebnis"]["punkte"] == 13
    assert len([p for p in prompts if "Folgeprüfung" not in p]) == 1  # die Aufgabe selbst wurde nur einmal gefragt


def test_typed_attempt_can_be_discarded_without_a_grade(desk):
    started = desk.post(_url("probeklausur"), headers=AUTH, json={"modus": "klausur", "layout_revision": 1})
    assert started.status_code == 200, started.text
    assert desk.delete(_url(BOGEN, id=started.json()["versuch"]["id"]), headers=AUTH).status_code == 200
    state = desk.get(_url("probeklausur"), headers=AUTH).json()
    assert state["versuch"] is None and state["kacheln"][0]["versuche"] == 0
    _start(desk)  # Papier ist sofort wieder möglich


@pytest.fixture
def downloads(monkeypatch, tmp_path):
    target = tmp_path / "Downloads"
    target.mkdir()
    monkeypatch.setattr(app_platform, "downloads_dir", lambda: target)
    core.update_json(DATA / paper.SETTINGS, {"downloads": False})
    return target


def test_airdropped_exam_is_found_by_name_after_opting_in(desk, downloads):
    attempt = _start(desk)
    code = attempt["papier"]["code"]
    (downloads / "Rechnung.pdf").write_bytes(b"%PDF fremd")
    written = downloads / f"Übung {code.lower()} 2.PDF"
    written.write_bytes(b"%PDF beschrieben")
    state = desk.get(_url(BOGEN), headers=AUTH).json()
    assert state["gefunden"] is None and not state["airdrop"]  # ohne Zustimmung kein Blick in „Downloads“
    state = _do(desk, "weg", id=attempt["id"], weg="airdrop")
    assert state["airdrop"] and state["gefunden"]["name"] == written.name and state["gefunden"]["ordner"] == "Downloads"
    assert "abgabe" not in state["versuch"]["papier"]  # erst auf Nachfrage
    handed = _do(desk, "abgeben-lokal", id=attempt["id"], pfade=[])
    assert handed["versuch"]["papier"]["abgabe"]["name"] == written.name and written.exists()
    assert _do(desk, "weg", id=attempt["id"], weg="airdrop-aus")["airdrop"] is False


def test_renamed_export_is_found_by_printed_code(desk, downloads, monkeypatch):
    attempt = _start(desk)
    _do(desk, "weg", id=attempt["id"], weg="airdrop")
    code, read = attempt["papier"]["code"], []

    def printed(file, changed, size):
        read.append(file.name)
        return f"Seite1{code}" if file.name == "Notiz.pdf" else "Rechnung"

    monkeypatch.setattr(paper, "_printed", printed)
    old = downloads / "alt.pdf"
    for name in ("Notiz.pdf", "Rechnung.pdf", "alt.pdf"):
        (downloads / name).write_bytes(b"%PDF " + name.encode())
    os.utime(old, (1, 1))
    assert desk.get(_url(BOGEN), headers=AUTH).json()["gefunden"]["name"] == "Notiz.pdf"
    assert "alt.pdf" not in read  # älter als die Klausur
    (downloads / "Notiz.pdf").unlink()
    empty = (paper.folder(DATA, attempt["id"]) / "bogen.pdf").read_bytes()
    (downloads / f"{code}.pdf").write_bytes(empty)
    assert desk.get(_url(BOGEN), headers=AUTH).json()["gefunden"] is None  # nur der leere Bogen


def test_unreadable_pdf_and_missing_permission(desk, downloads, monkeypatch):
    broken = downloads / "kaputt.pdf"
    broken.write_bytes(b"%PDF kaputt")
    assert paper._printed(broken, 1, 1) == ""

    scandir = os.scandir

    def denied(target="."):
        if target == downloads:  # nur dieser Ordner: Python 3.14 sucht auch mit glob über scandir
            raise PermissionError
        return scandir(target)

    attempt = _start(desk)
    monkeypatch.setattr(paper.os, "scandir", denied)
    response = desk.post(_url(f"{BOGEN}/weg"), headers=AUTH, json={"id": attempt["id"], "weg": "airdrop"})
    assert response.status_code == 400 and "Systemeinstellungen" in response.json()["detail"]
    assert not paper.watches_downloads(DATA)


@pytest.mark.parametrize(("changes", "suspicious"), [([0, 10], True), ([0, 32], False), ([0, None], False)])
def test_resaved_blank_sheet_only_warns(desk, monkeypatch, changes, suspicious):
    attempt = _start(desk)
    values = iter(changes)
    monkeypatch.setattr(page_images, "new_ink", lambda image, page: next(values))
    sent = _hand_in(desk, attempt)
    assert sent.status_code == 200 and sent.json()["versuch"]["papier"]["abgabe"]["leer"] is suspicious


def test_only_ink_on_free_paper_counts():
    width, blank = 20, bytearray([255] * 400)
    blank[100:120] = bytes(20)  # gedruckte Linie in Zeile 5
    shifted = bytearray(blank)
    shifted[120:140] = bytes([120] * 20)  # neu gerastert: Linie franst in Zeile 6 aus
    assert page_images.count_ink(shifted, blank, width) == 0
    pencil = bytearray(blank)
    pencil[305:315] = bytes([190] * 10)  # dünner Bleistift in Zeile 15
    pencil[0] = 0  # Ecke der Seite
    assert page_images.count_ink(pencil, blank, width) == 11
