"""StudyHub im Browser öffnen (für das Mikrofon): nur StudyHub-Adressen, Token wird mitgegeben."""

from fastapi.testclient import TestClient

from app import app

AUTH = {"x-app-token": "test-token"}


def test_open_browser_behaelt_studyhub_adresse(platform_calls):
    antwort = TestClient(app).post("/api/studyhub/open-browser", headers=AUTH,
                                   json={"hash": "#/modul/statistik-i/dokumente"})
    assert antwort.status_code == 200
    assert platform_calls == [("open_url", "http://testserver/ui/studyhub/index.html?t=test-token#/modul/statistik-i/dokumente")]


def test_open_browser_verwirft_fremde_adressen(platform_calls):
    TestClient(app).post("/api/studyhub/open-browser", headers=AUTH, json={"hash": "#/x?y=<script>"})
    assert platform_calls == [("open_url", "http://testserver/ui/studyhub/index.html?t=test-token")]


def test_open_browser_braucht_token(platform_calls):
    assert TestClient(app).post("/api/studyhub/open-browser", json={"hash": ""}).status_code == 403
    assert platform_calls == []
