"""Baustein „Artefakte & Links“: Speichern, Prüfung der Adressen, API (öffnen nur gespeicherte Adressen), MCP."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from mcp.server.mcpserver.exceptions import ToolError

import core
import features
import mcp_server
from app import app
from features.artefakte import logic

AUTH = {"x-app-token": "test-token"}
ARTEFAKT = "https://claude.ai/artifact/Beispiel123"


def _doc(relative: str = "Statistik/Vorlesung/07 Tests.txt"):
    path = core.MIRROR_DIR / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("Die Nullhypothese H0 wird getestet.", encoding="utf-8")


def _dir():
    return core.APP_DIR / "artefakte"


def _enable() -> None:
    features.set_enabled(features.get("artefakte"), True)


def test_add_update_delete_and_no_duplicates():
    entry = logic.add_link(_dir(), "Statistik", "  Altklausuren  ", ARTEFAKT, "GVWL nach Kapiteln")
    assert entry["art"] == "artefakt" and entry["titel"] == "Altklausuren"
    again = logic.add_link(_dir(), "Statistik", "Altklausuren 2", ARTEFAKT)
    assert again["id"] == entry["id"] and again["notiz"] == "GVWL nach Kapiteln"  # gleiche Adresse: aktualisiert
    other = logic.add_link(_dir(), "Statistik", "Wiki", "https://de.wikipedia.org/wiki/Hypothesentest")
    assert other["art"] == "link" and len(logic.links(_dir(), "Statistik")) == 2
    assert logic.update_link(_dir(), "Statistik", other["id"], titel="Wikipedia")["titel"] == "Wikipedia"
    logic.delete_link(_dir(), "Statistik", other["id"])
    assert [e["titel"] for e in logic.links(_dir(), "Statistik")] == ["Altklausuren 2"]
    with pytest.raises(logic.LinkError, match="nicht gefunden"):
        logic.delete_link(_dir(), "Statistik", "fehlt")


@pytest.mark.parametrize("url", ["http://claude.ai/artifact/x", "javascript:alert(1)", "file:///etc/passwd",
                                 "https://user:pw@claude.ai/x", "https://claude.ai/a b", "claude.ai/artifact/x", ""])
def test_rejects_unsafe_urls(url):
    with pytest.raises(logic.LinkError):
        logic.add_link(_dir(), "Statistik", "X", url)


def test_kind_detection():
    assert logic.kind("https://claude.site/artifacts/abc") == "artefakt"
    assert logic.kind("https://claude.ai/public/artifacts/abc") == "artefakt"
    assert logic.kind("https://claude.ai/chat/abc") == "link"
    assert logic.kind("https://example.org/artifact") == "link"


def test_api_overview_open_and_delete(platform_calls):
    _doc()
    _enable()
    client = TestClient(app)
    response = client.post("/api/artefakte", headers=AUTH,
                           json={"kurs": "Statistik", "titel": "<b>GVWL</b>", "url": ARTEFAKT})
    assert response.status_code == 200 and response.json()["titel"] == "&lt;b&gt;GVWL&lt;/b&gt;"
    lid = response.json()["id"]
    detail = client.get("/api/studyhub", headers=AUTH).json()["details"]["statistik"]["features"]["artefakte"]
    assert detail["links"][0]["host"] == "claude.ai" and detail["info"] == "1 Artefakt"
    assert client.post(f"/api/artefakte/{lid}/oeffnen", headers=AUTH, json={"kurs": "Statistik"}).status_code == 200
    assert ("open_url", ARTEFAKT) in platform_calls
    assert client.post("/api/artefakte/fehlt/oeffnen", headers=AUTH, json={"kurs": "Statistik"}).status_code == 404
    assert client.post("/api/artefakte", headers=AUTH,
                       json={"kurs": "Statistik", "titel": "X", "url": "http://x.de/a"}).status_code == 400
    assert client.post("/api/artefakte", headers=AUTH,
                       json={"kurs": "Erfunden", "titel": "X", "url": ARTEFAKT}).status_code == 404
    assert client.post("/api/artefakte", json={"kurs": "Statistik", "titel": "X", "url": ARTEFAKT}).status_code == 403
    assert client.delete(f"/api/artefakte/{lid}?kurs=Statistik", headers=AUTH).status_code == 200
    assert logic.links(_dir(), "Statistik") == []


def test_routes_answer_404_when_feature_off():
    _doc()
    response = TestClient(app).post("/api/artefakte", headers=AUTH,
                                    json={"kurs": "Statistik", "titel": "X", "url": ARTEFAKT})
    assert response.status_code == 404


def test_course_rename_moves_links():
    logic.add_link(_dir(), "Statistik", "GVWL", ARTEFAKT)
    features.course_renamed("Statistik", "Statistik I")
    assert logic.links(_dir(), "Statistik") == [] and logic.links(_dir(), "Statistik I")[0]["titel"] == "GVWL"


def _call(name: str, arguments: dict):
    result = asyncio.run(mcp_server.mcp.call_tool(name, arguments))
    return json.loads(result.content[0].text)


def test_mcp_adds_lists_and_removes_links():
    _doc()
    saved = _call("add_course_link", {"course": "statistik", "titel": "GVWL", "url": ARTEFAKT, "notiz": "Altklausuren"})
    assert saved["kurs"] == "Statistik" and saved["art"] == "artefakt" and "ausgeschaltet" in saved["hinweis"]
    _enable()
    listed = _call("list_course_links", {})
    assert listed["kurse"]["Statistik"][0]["url"] == ARTEFAKT and listed["hinweis"] == ""
    assert _call("list_course_links", {"course": "Statistik"})["kurse"]["Statistik"][0]["titel"] == "GVWL"
    with pytest.raises(ToolError):
        _call("add_course_link", {"course": "Statistik", "titel": "X", "url": "ftp://x"})
    with pytest.raises(ToolError):
        _call("add_course_link", {"course": "Erfunden", "titel": "X", "url": ARTEFAKT})
    assert _call("remove_course_link", {"course": "Statistik", "link_id": saved["id"]})["entfernt"]
    assert _call("list_course_links", {"course": "Statistik"})["kurse"]["Statistik"] == []
