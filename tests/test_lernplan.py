"""Lernplan: Rückwärtsrechnung, Strategie nur mit wörtlichem Beleg, Signale, API. Nie ein echter KI-Aufruf."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

import ai
import core
import lernplan
import studyhub
from app import app

AUTH = {"x-app-token": "test-token"}
STRATEGY_TEXT = ("Ich habe vier Wochen vor der Klausur angefangen. Zuerst habe ich jede Vorlesung einmal "
                 "durchgearbeitet. Danach habe ich alle Übungsaufgaben gerechnet und zuletzt möglichst viele "
                 "Altklausuren gelöst. " * 2)


@pytest.fixture
def course(monkeypatch):
    path = core.MIRROR_DIR / "Statistik" / "Vorlesung" / "01 Einführung.pdf"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"%PDF-1.4")
    return "Statistik"


def test_schedule_runs_backwards_and_covers_every_day():
    phases = [dict(p) for p in lernplan.DEFAULT["phasen"]]
    sched = lernplan.schedule(date(2027, 2, 6), date(2027, 1, 1), 28, phases)
    assert sched["start"] == "2027-01-09"  # Termin minus 28 Tage
    rows = sched["phasen"]
    assert rows[0]["von"] == "2027-01-09" and rows[-1]["bis"] == "2027-02-05"
    for before, after in zip(rows, rows[1:], strict=False):  # lückenlos, ohne Überlappung
        assert date.fromisoformat(after["von"]).toordinal() == date.fromisoformat(before["bis"]).toordinal() + 1
    assert not sched["verkuerzt"]


def test_schedule_shortens_when_exam_is_closer_than_lead():
    sched = lernplan.schedule(date(2027, 1, 11), date(2027, 1, 1), 28, [dict(p) for p in lernplan.DEFAULT["phasen"]])
    assert sched["verkuerzt"] and sched["start"] == "2027-01-01" and sched["phasen"][-1]["bis"] <= "2027-01-10"


def test_plan_without_date_and_with_unknown_evidence(course):
    result = lernplan.plan(course, date(2027, 1, 1), [])
    assert result["termin"] is None and result["breit"]
    assert {a["feld"] for a in result["angaben"] if a["status"] == "unbekannt"} == {"format", "schwerpunkte"}
    assert "breit" in result["hinweis"]


def test_manual_notes_need_a_status_and_lift_the_broad_warning(course):
    with pytest.raises(ValueError):
        lernplan.settings(course, None, [{"feld": "format", "text": "MC", "status": "sicher"}])
    lernplan.settings(course, 21, [{"feld": "format", "text": "Multiple Choice", "status": "erfahrungsbericht"},
                                   {"feld": "schwerpunkte", "text": "Kapitel 1 bis 4", "status": "belegt",
                                    "quelle": "Lehrstuhl"}])
    result = lernplan.plan(course, date(2027, 1, 1), [])
    assert not result["breit"] and result["vorlauf"] == 21 and result["vorlauf_eigen"]


def test_plan_current_phase_uses_signals(course):
    studyhub.set_exam(course, "2027-02-06")
    result = lernplan.plan(course, date(2027, 1, 12), [])
    current = [p for p in result["phasen"] if p["aktuell"]]
    assert len(current) == 1 and current[0]["art"] == "stoff"
    assert current[0]["heute"]["offen"] == 1  # eine Vorlesungsdatei nicht abgehakt
    assert all(p["art"] == "stoff" for p in result["phasen"])  # Reader aus: seine Schrittarten fehlen


def test_strategy_keeps_only_quoted_steps(course):
    output = {"vorlauf_tage": 28, "vorlauf_zitat": "vier Wochen vor der Klausur angefangen", "schritte": [
        {"art": "stoff", "name": "Vorlesungen", "anteil": 50, "zitat": "jede Vorlesung einmal durchgearbeitet"},
        {"art": "aufgaben", "name": "Übungen", "anteil": 30, "zitat": "alle Übungsaufgaben gerechnet"},
        {"art": "altklausuren", "name": "Erfunden", "anteil": 20, "zitat": "Das steht nirgends im Text so drin"},
    ]}
    strategy = lernplan.parse_strategy(output, STRATEGY_TEXT, ["stoff", "aufgaben", "altklausuren"], "bericht.pdf")
    assert [p["art"] for p in strategy["phasen"]] == ["stoff", "aufgaben"]
    assert strategy["status"] == "erfahrungsbericht" and strategy["vorlauf"] == 28
    with pytest.raises(ai.AIError):
        invented = {"schritte": [{"art": "stoff", "name": "x", "anteil": 0, "zitat": "frei erfunden aber lang genug"}]}
        lernplan.parse_strategy(invented, STRATEGY_TEXT, ["stoff"], "x")
    unquoted = lernplan.parse_strategy({**output, "vorlauf_zitat": "irgendetwas anderes das nicht vorkommt"},
                                       STRATEGY_TEXT, ["stoff", "aufgaben"], "x")
    assert unquoted["vorlauf"] is None  # Vorlauf ohne Beleg bleibt der Startwert


def test_new_signal_kind_is_available_without_engine_change(course, monkeypatch):
    monkeypatch.setattr(lernplan, "SIGNALS", dict(lernplan.SIGNALS))
    monkeypatch.setattr(lernplan, "LABELS", dict(lernplan.LABELS))
    lernplan.register_signal("videos", "Videos ansehen", lambda c: {"offen": 3, "text": "3 Videos", "tab": None})
    assert "videos" in lernplan.kinds()
    with pytest.raises(ValueError):
        lernplan.register_signal("Ungültig!", "x", lambda c: None)


def test_api_roundtrip_and_strategy_from_file(course, monkeypatch):
    client = TestClient(app)
    folder = core.MIRROR_DIR / "Statistik" / "Eigene Dateien" / "Lernstrategie"
    folder.mkdir(parents=True)
    (folder / "Bericht.txt").write_text(STRATEGY_TEXT, encoding="utf-8")
    studyhub.set_exam(course, "2099-02-06")
    plan = client.get("/api/lernplan", params={"kurs": course}, headers=AUTH).json()
    assert plan["strategie"]["quelle"] == "Startwert" and plan["dateien"][0]["name"] == "Bericht.txt"

    def fake_complete(provider, system, prompt, schema, model):
        return {"vorlauf_tage": 0, "vorlauf_zitat": "", "schritte": [
            {"art": "stoff", "name": "Vorlesungen", "anteil": 0, "zitat": "jede Vorlesung einmal durchgearbeitet"}]}

    monkeypatch.setattr(ai, "complete", fake_complete)
    pfad = plan["dateien"][0]["pfad"]
    done = client.post("/api/lernplan/strategie", json={"kurs": course, "pfad": pfad}, headers=AUTH)
    assert done.status_code == 200 and done.json()["strategie"]["quelle"] == "Bericht.txt"
    wrong = {"kurs": course, "pfad": "Statistik/Vorlesung/01 Einführung.pdf"}
    assert client.post("/api/lernplan/strategie", json=wrong, headers=AUTH).status_code == 400
    removed = client.delete("/api/lernplan/strategie", params={"kurs": course}, headers=AUTH).json()
    assert removed["strategie"]["quelle"] == "Startwert"
    bad = client.put("/api/lernplan", json={"kurs": course, "vorlauf": 3}, headers=AUTH)
    assert bad.status_code == 400
    assert client.get("/api/lernplan", params={"kurs": "Gibt es nicht"}, headers=AUTH).status_code == 404


def test_reader_adds_its_step_kinds_and_evidence_only_when_active(course):
    studyhub.set_exam(course, "2027-02-06")
    assert set(lernplan.plan(course, date(2027, 1, 30), [])["arten"]) == {"stoff"}
    result = lernplan.plan(course, date(2027, 2, 5), ["reader"])  # ein Tag vor dem Termin: nur der letzte Schritt
    assert {"aufgaben", "altklausuren", "fehler"} <= set(result["arten"])
    last = [p for p in result["phasen"] if p["aktuell"]][0]
    assert [p["art"] for p in result["phasen"]] == ["fehler"] and result["verkuerzt"]
    assert last["art"] == "fehler" and last["heute"]["offen"] == 0
    exams = {course: {"k1": {"id": "k1", "titel": "Klausur 2023", "pfad": "x", "art": "original", "pool": [],
                             "aufgaben": [{"optionen": ["a", "b"]}, {"optionen": []}]}}}
    core.save_json(core.APP_DIR / "reader" / "altklausuren.json", exams)
    facts = {a["feld"]: a for a in lernplan.plan(course, date(2027, 1, 30), ["reader"])["angaben"]}
    assert facts["format"]["status"] == "belegt" and "1 von 2" in facts["format"]["text"]
    assert facts["schwerpunkte"]["status"] == "unbekannt"  # keine Themen erfasst: nicht raten
