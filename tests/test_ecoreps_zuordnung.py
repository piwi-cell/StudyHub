"""Zuordnung Vorlesung ↔ ecoreps-Kapitel: Ablage, Übersicht, API und KI-Vorschlag (Anbieter ersetzt)."""

import shutil

import pytest
from fastapi.testclient import TestClient
from test_ecoreps import FakeClient, _fake_downloader

import ai
import core
import library
from ecoreps import pipeline, store, takeout, zuordnung

AUTH = {"x-app-token": "test-token"}


@pytest.fixture
def kurs(tmp_path):
    """Abgeglichener Kurs „demo“ im Kursordner FIMA mit einer Vorlesungsdatei im Spiegel."""
    core.save_config({**core.load_config(), "target_dir": str(tmp_path / "Bibliothek"),
                      "features": {"ecoreps": {"enabled": True}}})
    store.set_course_folder("demo", "FIMA")
    pipeline.sync_course("demo", FakeClient(), downloader=_fake_downloader([]))
    lecture = core.MIRROR_DIR / "FIMA" / "Vorlesung 1.txt"
    lecture.parent.mkdir(parents=True, exist_ok=True)
    lecture.write_text("Zahlungsströme und Barwert, Kapitel 1", encoding="utf-8")
    library.scan()
    return lecture


@pytest.fixture
def client():
    from app import app

    return TestClient(app)


def _hash(lecture):
    return ai.file_hash(lecture)


def test_chapters_only_with_content(kurs):
    ids = {c["id"] for c in zuordnung.chapters("demo")}
    assert {"c11", "c2"} <= ids
    assert all({"id", "nr", "titel", "bereich"} == set(c) for c in zuordnung.chapters("demo"))


def test_assign_survives_rename_and_clear(kurs):
    zuordnung.assign("demo", _hash(kurs), "c11", "FIMA/Vorlesung 1.txt")
    renamed = kurs.with_name("Folien Woche 1.txt")
    kurs.rename(renamed)
    library.scan()
    hashes = {e["path"]: e["hash"] for e in library.entries("FIMA")}
    found = zuordnung.for_files("demo", hashes)
    assert list(found) == ["FIMA/Folien Woche 1.txt"] and found["FIMA/Folien Woche 1.txt"]["id"] == "c11"
    zuordnung.assign("demo", _hash(renamed), None)
    assert zuordnung.for_files("demo", hashes) == {}


def test_assign_rejects_unknown_chapter_and_origin(kurs):
    with pytest.raises(store.StoreError, match="Kapitel"):
        zuordnung.assign("demo", _hash(kurs), "gibtsnicht")
    with pytest.raises(store.StoreError, match="Herkunft"):
        zuordnung.assign("demo", _hash(kurs), "c11", by="zufall")


def test_api_set_overview_and_scope(kurs, client):
    from features import ecoreps as feature

    base = "/api/ecoreps/zuordnung/demo"
    assert client.get(f"{base}/kapitel").status_code == 403  # ohne Sitzungs-Token
    assert any(c["id"] == "c11" for c in client.get(f"{base}/kapitel", headers=AUTH).json())
    assert client.put(base, headers=AUTH, json={"datei": "FIMA/Vorlesung 1.txt", "kapitel": "x"}).status_code == 400
    assert client.put(base, headers=AUTH, json={"datei": "Anderer Kurs/a.txt", "kapitel": "c11"}).status_code == 400
    assert client.put("/api/ecoreps/zuordnung/fremd", headers=AUTH,
                      json={"datei": "FIMA/Vorlesung 1.txt", "kapitel": "c11"}).status_code == 404
    kept = {"datei": "FIMA/Vorlesung 1.txt", "kapitel": "c11"}
    assert client.put(f"{base}?by=ki", headers=AUTH, json=kept).status_code == 200
    view = feature.CourseView(name="FIMA", files=[], ai_entries={})
    entry = feature.overview(None, view)["zuordnung"]["FIMA/Vorlesung 1.txt"]
    assert entry["id"] == "c11" and entry["von"] == "ki" and entry["nr"] == "01.01"
    assert client.put(base, headers=AUTH, json={"datei": "FIMA/Vorlesung 1.txt", "kapitel": None}).status_code == 200
    assert "zuordnung" in feature.overview(None, view) and not feature.overview(None, view)["zuordnung"]


def test_suggest_filters_to_known_chapters_and_saves_nothing(kurs, client, monkeypatch):
    seen = {}

    def fake_complete(provider, system, prompt, schema, model=None):
        item = schema["properties"]["vorschlaege"]["items"]["properties"]
        seen.update(provider=provider, prompt=prompt, ids=item["id"]["enum"])
        return {"vorschlaege": [{"id": "c11", "grund": "Barwert"}, {"id": "erfunden", "grund": "x"},
                                {"id": "c11", "grund": "doppelt"}, "kaputt"]}

    monkeypatch.setattr(ai, "complete", fake_complete)
    result = client.post("/api/ecoreps/zuordnung/demo/vorschlag", headers=AUTH, json={"datei": "FIMA/Vorlesung 1.txt"})
    assert result.status_code == 200
    assert [v["id"] for v in result.json()["vorschlaege"]] == ["c11"]
    assert "Barwert" in seen["prompt"] and "c11" in seen["ids"] and "erfunden" not in seen["ids"]
    assert zuordnung.load("demo") == {}  # nur nach Klick gespeichert


def test_suggest_errors(kurs, client, monkeypatch):
    def broken(*args, **kwargs):
        raise ai.AIError("Kein Netz")

    monkeypatch.setattr(ai, "complete", broken)
    body = {"datei": "FIMA/Vorlesung 1.txt"}
    assert client.post("/api/ecoreps/zuordnung/demo/vorschlag", headers=AUTH, json=body).status_code == 502
    scan = core.MIRROR_DIR / "FIMA" / "Scan.pdf"
    scan.write_bytes(b"%PDF-1.4 kaputt")
    response = client.post("/api/ecoreps/zuordnung/demo/vorschlag", headers=AUTH, json={"datei": "FIMA/Scan.pdf"})
    assert response.status_code == 400 and "Text" in response.json()["detail"]


def test_assignments_travel_in_package(kurs, tmp_path):
    zuordnung.assign("demo", _hash(kurs), "c11", "FIMA/Vorlesung 1.txt")
    package = takeout.export_package(tmp_path / "aus")["datei"]
    shutil.rmtree(store.tech_dir())
    takeout.import_package(package)
    assert zuordnung.load("demo")[_hash(kurs)]["kapitel"] == "c11"
