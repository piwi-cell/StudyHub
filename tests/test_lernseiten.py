"""Baustein „Lernseiten“: Speichern, Lernstand, KI-Erstellung, Übernahme der alten Kurs-Skills, MCP."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from mcp.server.mcpserver.exceptions import ToolError

import ai
import core
import features
import mcp_server
from app import app
from features.lernseiten import logic

AUTH = {"x-app-token": "test-token"}
PAGE = {"titel": "Formeln", "beschreibung": "Alles zum Zins", "bloecke": [
    {"typ": "abschnitt", "titel": "Zinsrechnung"},
    {"typ": "formel", "titel": "Endwert", "formel": "K_n = K_0 · q^n", "text": "q = 1 + i", "quelle": "[VL01 · F3]"},
    {"typ": "aufgabe", "titel": "<b>A1</b>", "text": "Berechne K_5.", "loesung": "1.000 · 1,05^5",
     "schwierigkeit": "leicht"},
    {"typ": "mindmap", "titel": "Zins", "punkte": ["einfach", " ", "Zinseszins"]},
]}


def _doc(relative: str = "Statistik/Vorlesung/07 Tests.txt", text: str = "Die Nullhypothese H0 wird getestet. " * 20):
    path = core.MIRROR_DIR / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _enable() -> None:
    features.set_enabled(features.get("lernseiten"), True)


def _dir():
    return core.APP_DIR / "lernseiten"


def test_save_keeps_task_state_when_page_is_revised():
    page = logic.save_page(_dir(), "Statistik", PAGE, "test")
    assert page["id"] == "formeln" and [b["typ"] for b in page["bloecke"]][:2] == ["abschnitt", "formel"]
    assert page["bloecke"][3]["punkte"] == ["einfach", "Zinseszins"]  # leere Punkte fallen weg
    task = page["bloecke"][2]["id"]
    logic.set_state(_dir(), "Statistik", "formeln", task, "nochmal")
    with pytest.raises(logic.PageError, match="schon die Lernseite"):
        logic.save_page(_dir(), "Statistik", PAGE, "test")
    revised = {**PAGE, "bloecke": [{"typ": "text", "text": "Neu vorne"}, *PAGE["bloecke"]]}
    again = logic.save_page(_dir(), "Statistik", revised, "test", overwrite=True)
    assert next(b for b in again["bloecke"] if b["typ"] == "aufgabe")["stand"] == "nochmal"
    assert logic.open_tasks(again) == 1
    logic.set_state(_dir(), "Statistik", "formeln", task, "gekonnt")
    assert logic.open_tasks(logic.pages(_dir(), "Statistik")[0]) == 0
    second = logic.save_page(_dir(), "Statistik", {**PAGE, "titel": "Formeln!"}, "test")
    assert second["id"] == "formeln-2"
    for bad in ({"titel": "", "bloecke": [{"typ": "text"}]}, {"titel": "X", "bloecke": []},
                {"titel": "X", "bloecke": [{"typ": "video"}]}, {"titel": "X", "bloecke": [{"typ": "text", "y": 1}]}):
        with pytest.raises(logic.PageError):
            logic.save_page(_dir(), "Statistik", bad, "test")
    with pytest.raises(logic.PageError):
        logic.set_state(_dir(), "Statistik", "formeln", task, "vielleicht")


def test_api_lists_renames_marks_and_deletes_pages():
    _doc()
    _enable()
    client = TestClient(app)
    logic.save_page(_dir(), "Statistik", PAGE, "test")
    detail = client.get("/api/studyhub", headers=AUTH).json()["details"]["statistik"]["features"]["lernseiten"]
    assert detail["seiten"][0]["bloecke"][2]["titel"] == "&lt;b&gt;A1&lt;/b&gt;"  # maskiert
    assert detail["heute"][0]["tab"] == "seite-formeln" and detail["info"] == "1 Lernseite"
    task = detail["seiten"][0]["bloecke"][2]["id"]
    answer = client.post("/api/lernseiten/formeln/stand", headers=AUTH,
                         json={"kurs": "Statistik", "block": task, "stand": "gekonnt"})
    assert answer.json() == {"block": task, "stand": "gekonnt"}
    detail = client.get("/api/studyhub", headers=AUTH).json()["details"]["statistik"]["features"]["lernseiten"]
    assert "heute" not in detail
    assert client.patch("/api/lernseiten/formeln", headers=AUTH,
                        json={"kurs": "Statistik", "titel": "Zinsformeln"}).json()["titel"] == "Zinsformeln"
    assert client.delete("/api/lernseiten/gibtsnicht?kurs=Statistik", headers=AUTH).status_code == 404
    assert client.delete("/api/lernseiten/formeln?kurs=Erfunden", headers=AUTH).status_code == 404
    assert client.delete("/api/lernseiten/formeln?kurs=Statistik").status_code == 403
    assert client.delete("/api/lernseiten/formeln?kurs=Statistik", headers=AUTH).json() == {"ok": True}
    assert logic.pages(_dir(), "Statistik") == []


def test_switched_off_pages_answer_404():
    _doc()
    features.set_enabled(features.get("lernseiten"), False)
    assert TestClient(app).delete("/api/lernseiten/x?kurs=Statistik", headers=AUTH).status_code == 404


def test_create_from_free_wish_uses_course_material(monkeypatch):
    _doc()
    _doc("Mathe/Skript.txt", "Ableitungen " * 50)
    _enable()
    seen = {}

    def complete(provider, system, prompt, schema, model):
        seen.update(prompt=prompt, schema=schema, system=system)
        return {"titel": "Glossar", "beschreibung": "", "bloecke": [
            {"typ": "begriff", "titel": "H0", "text": "Nullhypothese", "formel": "", "loesung": "",
             "schwierigkeit": "", "punkte": [], "quelle": "07 Tests, S. 1"}]}

    monkeypatch.setattr(ai, "complete", complete)
    client = TestClient(app)
    body = {"kurs": "Statistik", "wunsch": "Mach mir ein Glossar"}
    assert client.post("/api/lernseiten/erstellen", headers=AUTH, json=body).json() == {"id": "glossar",
                                                                                         "titel": "Glossar"}
    assert "Mach mir ein Glossar" in seen["prompt"] and "Ableitungen" not in seen["prompt"]
    assert seen["schema"] is logic.SCHEMA and "aufgabe:" in seen["system"]
    second = client.post("/api/lernseiten/erstellen", headers=AUTH, json=body).json()
    assert second == {"id": "glossar-2", "titel": "Glossar 2"}  # nichts überschrieben
    assert client.post("/api/lernseiten/erstellen", headers=AUTH,
                       json={"kurs": "Leer", "wunsch": "Glossar"}).status_code == 404


def test_schema_is_strict_for_every_provider():
    def strict(node):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False and set(node["required"]) == set(node["properties"])
            for child in node["properties"].values():
                strict(child)
        if node.get("type") == "array":
            strict(node["items"])
    strict(logic.SCHEMA)
    assert set(logic.SCHEMA["properties"]["bloecke"]["items"]["properties"]["typ"]["enum"]) == set(logic.BLOCK_TYPES)


def test_old_course_skills_become_pages_once():
    legacy = core.APP_DIR / logic.LEGACY_SKILLS
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_text(json.dumps({"Statistik": {
        "glossar": {"output": {"begriffe": [{"begriff": "H0", "erklaerung": "Nullhypothese", "quelle": "S. 1"}]}},
        "formelsammlung": {"output": {"gruppen": [{"thema": "Tests", "formeln": [
            {"name": "z", "formel": "z = x/σ", "erklaerung": "Teststatistik", "quelle": "S. 2"}]}]}},
        "mindmap": {"output": {"zentrum": "Statistik", "aeste": []}},  # leer: keine Seite
    }}), encoding="utf-8")
    feature = features.get("lernseiten")
    features.migrate(feature)
    pages = logic.pages(_dir(), "Statistik")
    assert [p["titel"] for p in pages] == ["Glossar", "Formelsammlung"]
    assert [b["typ"] for b in pages[1]["bloecke"]] == ["abschnitt", "formel"]
    assert legacy.exists()  # alte Datei bleibt liegen
    features.migrate(feature)
    assert len(logic.pages(_dir(), "Statistik")) == 2


def test_course_rename_moves_pages():
    logic.save_page(_dir(), "Statistik", PAGE, "test")
    features.course_renamed("Statistik", "Statistik I")
    assert logic.pages(_dir(), "Statistik") == [] and logic.pages(_dir(), "Statistik I")[0]["titel"] == "Formeln"


def _call(name: str, arguments: dict):
    result = asyncio.run(mcp_server.mcp.call_tool(name, arguments))
    return json.loads(result.content[0].text)


def test_mcp_saves_lists_reads_and_deletes_pages():
    _doc()
    saved = _call("save_learning_page", {"course": "statistik", "titel": "Formeln", "bloecke": PAGE["bloecke"]})
    assert saved["id"] == "formeln" and saved["kurs"] == "Statistik" and "ausgeschaltet" in saved["hinweis"]
    _enable()
    listed = _call("list_learning_pages", {"course": "Statistik"})
    assert listed["seiten"][0]["bloecke"] == {"abschnitt": 1, "formel": 1, "aufgabe": 1, "mindmap": 1}
    assert listed["seiten"][0]["aufgaben_offen"] == 1 and listed["hinweis"] == ""
    assert _call("read_learning_page", {"course": "Statistik", "page_id": "formeln"})["bloecke"][2]["titel"] == \
        "<b>A1</b>"  # über MCP unmaskiert
    with pytest.raises(ToolError):
        _call("save_learning_page", {"course": "Statistik", "titel": "Formeln", "bloecke": PAGE["bloecke"]})
    with pytest.raises(ToolError):
        _call("save_learning_page", {"course": "Statistik", "titel": "X", "bloecke": [{"typ": "video"}]})
    with pytest.raises(ToolError):
        _call("save_learning_page", {"course": "Erfunden", "titel": "X", "bloecke": [{"typ": "text"}]})
    revised = _call("save_learning_page", {"course": "Statistik", "titel": "Zins", "page_id": "formeln",
                                           "bloecke": [{"typ": "text", "text": "Kurz"}]})
    assert revised["id"] == "formeln" and revised["bloecke"] == 1
    assert _call("delete_learning_page", {"course": "Statistik", "page_id": "formeln"})["geloescht"]
    assert _call("list_learning_pages", {"course": "Statistik"})["seiten"] == []
