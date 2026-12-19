"""ecoreps-Paket (Takeout und Import) mit künstlichen Daten: Positivliste, Round-Trip, Sicherheit."""

import json
import shutil
import time
import zipfile

import pytest
from fastapi.testclient import TestClient
from test_ecoreps import FakeClient, _fake_downloader

import core
from ecoreps import jobs, pipeline, store, takeout

AUTH = {"x-app-token": "test-token"}


@pytest.fixture
def bestand(tmp_path):
    """Ein abgeglichener Kurs „demo“ im Kursordner FIMA mit Videos und einem Browser-Profil samt Cookie."""
    target = tmp_path / "Bibliothek"
    core.save_config({**core.load_config(), "target_dir": str(target)})
    store.set_course_folder("demo", "FIMA")
    store.save_settings({"videos": True})
    pipeline.sync_course("demo", FakeClient(), downloader=_fake_downloader([]))
    store.set_progress("demo", "erledigt", "c11", True)
    profile = store.tech_dir() / "profile" / "Default"
    profile.mkdir(parents=True)
    (profile / "Cookies").write_text("GEHEIM-COOKIE", encoding="utf-8")
    store.set_logged_in(True)
    (store.tech_dir() / "demo" / "video-tmp").mkdir()
    (store.tech_dir() / "demo" / "video-tmp" / "halb.mp4").write_bytes(b"x")
    return target


def _wipe_machine(target):
    """Zweitrechner: kein ecoreps-Bestand, kein Spiegel, leerer Zielordner."""
    shutil.rmtree(store.tech_dir())
    shutil.rmtree(core.MIRROR_DIR, ignore_errors=True)
    shutil.rmtree(target)
    core.save_config({**core.load_config(), "target_dir": str(target)})


def test_export_uses_positive_list_and_never_secrets(bestand, tmp_path):
    result = takeout.export_package(tmp_path / "aus")
    archive = zipfile.ZipFile(result["datei"])
    names = archive.namelist()
    assert names[-1] == "manifest.json"
    assert not any("profile" in n or "anmeldung" in n or "Cookies" in n or "video-tmp" in n or "einstellungen" in n
                   for n in names)
    assert any(n.startswith("technik/demo/chapters/") for n in names)
    assert any(n.startswith("pdf/demo/") and n.endswith(".pdf") for n in names)
    assert sum(n.startswith("video/demo/Videos/") for n in names) == 2
    assert all(i.compress_type == zipfile.ZIP_STORED for i in archive.infolist())
    assert b"GEHEIM-COOKIE" not in b"".join(archive.read(n) for n in names)
    manifest = json.loads(archive.read("manifest.json"))
    assert manifest["format"] == "studyhub-ecoreps" and manifest["kurse"] == {"demo": "FIMA"}
    assert "Nicht weitergeben" in manifest["hinweis"]
    assert not list((tmp_path / "aus").glob(".*part"))


def test_export_without_videos_and_overwrite_protection(bestand, tmp_path):
    result = takeout.export_package(tmp_path / "ohne.zip", include_videos=False)
    assert not any(n.startswith("video/") for n in zipfile.ZipFile(result["datei"]).namelist())
    with pytest.raises(takeout.TakeoutError, match="gibt es schon"):
        takeout.export_package(tmp_path / "ohne.zip")


def test_export_empty_stock(tmp_path):
    with pytest.raises(takeout.TakeoutError, match="noch keinen ecoreps-Bestand"):
        takeout.export_package(tmp_path / "leer")


def test_round_trip_and_idempotent_import(bestand, tmp_path):
    package = takeout.export_package(tmp_path / "aus")["datei"]
    before = {p.relative_to(bestand).as_posix(): p.read_bytes() for p in (bestand / "FIMA" / "ecoreps").rglob("*.mp4")}
    pdfs = {p.relative_to(core.MIRROR_DIR).as_posix(): p.read_bytes() for p in core.MIRROR_DIR.rglob("*.pdf")}
    _wipe_machine(bestand)

    result = takeout.import_package(package)
    assert result["fehler"] == [] and result["neu"] > 0 and result["kurse"] == ["demo"]
    assert store.course_folders() == {"demo": "FIMA"}
    assert {p.relative_to(bestand).as_posix(): p.read_bytes()
            for p in (bestand / "FIMA" / "ecoreps").rglob("*.mp4")} == before
    assert {p.relative_to(core.MIRROR_DIR).as_posix(): p.read_bytes() for p in core.MIRROR_DIR.rglob("*.pdf")} == pdfs
    assert store.progress("demo")["erledigt"] == ["c11"]
    assert len(store.load_video_index("demo")) == 2
    assert (bestand / "FIMA" / "ecoreps" / "Kursseite.html").is_file()
    assert store.logged_in() is None and not (store.tech_dir() / "profile").exists()

    again = takeout.import_package(package)  # nichts doppelt, keine „(2)“-Videos
    assert again["neu"] == 0 and again["fehler"] == []
    assert not list((bestand / "FIMA").rglob("* (2).mp4"))


def test_import_keeps_local_data_and_progress(bestand, tmp_path):
    package = takeout.export_package(tmp_path / "aus")["datei"]
    store.set_progress("demo", "erledigt", "lokal", True)
    store.set_course_folder("demo", "Finanzmathematik")  # Zweitrechner nennt den Kursordner anders
    result = takeout.import_package(package)
    assert result["fehler"] == []
    assert store.course_folders() == {"demo": "Finanzmathematik"}
    assert store.progress("demo")["erledigt"] == ["c11", "lokal"]
    assert any((bestand / "Finanzmathematik" / "ecoreps" / "Videos").rglob("*.mp4"))


def test_import_without_target_dir_skips_videos(bestand, tmp_path):
    package = takeout.export_package(tmp_path / "aus")["datei"]
    _wipe_machine(bestand)
    core.save_config({**core.load_config(), "target_dir": ""})
    result = takeout.import_package(package)
    assert result["ohne_videos"] is True and store.load_video_index("demo") == {}
    assert any(core.MIRROR_DIR.rglob("*.pdf"))


def _rewrite(source, target, change):
    """Kopie des Pakets, in der `change(name, data)` einzelne Einträge verändert (None = weglassen)."""
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as new:
        for info in old.infolist():
            data = change(info.filename, old.read(info.filename))
            if data is not None:
                new.writestr(info.filename, data)


def test_import_rejects_corrupt_and_hostile_packages(bestand, tmp_path):
    package = takeout.export_package(tmp_path / "aus")["datei"]
    _wipe_machine(bestand)

    flipped = tmp_path / "kaputt.zip"
    _rewrite(package, flipped, lambda n, d: b"Z" + d[1:] if n.endswith(".pdf") else d)
    result = takeout.import_package(flipped)
    assert result["fehler"] and all("Hash" in f for f in result["fehler"])
    assert not any(core.MIRROR_DIR.rglob("*.pdf"))

    def evil(name, data):
        if name != "manifest.json":
            return data
        manifest = json.loads(data)
        manifest["dateien"][0]["name"] = "technik/demo/../../../etc/passwd"
        return json.dumps(manifest).encode()

    hostile = tmp_path / "boese.zip"
    _rewrite(package, hostile, evil)
    with pytest.raises(takeout.TakeoutError, match="Ungültiger Eintrag"):
        takeout.import_package(hostile)

    def profile(name, data):
        if name != "manifest.json":
            return data
        manifest = json.loads(data)
        manifest["dateien"][0]["name"] = "technik/demo/profile/Default/Cookies"
        manifest["dateien"][0]["art"] = "technik"
        return json.dumps(manifest).encode()

    smuggled = tmp_path / "cookie.zip"
    _rewrite(package, smuggled, profile)
    with pytest.raises(takeout.TakeoutError, match="Ungültiger Eintrag"):
        takeout.import_package(smuggled)


def test_import_rejects_foreign_and_newer_formats(bestand, tmp_path):
    other = tmp_path / "fremd.zip"
    with zipfile.ZipFile(other, "w") as archive:
        archive.writestr("a.txt", "x")
    with pytest.raises(takeout.TakeoutError, match="kein StudyHub-ecoreps-Paket"):
        takeout.import_package(other)
    package = takeout.export_package(tmp_path / "aus")["datei"]
    newer = tmp_path / "neu.zip"
    _rewrite(package, newer, lambda n, d: json.dumps({**json.loads(d), "version": 99}).encode()
             if n == "manifest.json" else d)
    with pytest.raises(takeout.TakeoutError, match="neueren"):
        takeout.import_package(newer)
    with pytest.raises(takeout.TakeoutError, match="ZIP-Datei"):
        takeout.import_package(tmp_path / "gibtsnicht.zip")


def _wait():
    for _ in range(200):
        if not jobs.running():
            return
        time.sleep(0.05)
    raise AssertionError("Aufgabe endet nicht")


def test_api_export_and_import(bestand, tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "DEMO", False)
    client = TestClient(app_module.app)
    assert client.post("/api/ecoreps/paket/export", json={}).status_code == 403
    export = client.post("/api/ecoreps/paket/export", headers=AUTH, json={"ziel": str(tmp_path / "aus")})
    assert export.status_code == 200
    _wait()
    state = client.get("/api/ecoreps", headers=AUTH).json()["aufgabe"]
    assert state["fehler"] is None and state["aufgabe"] == "paket-export" and state["ergebnis"]["dateien"] > 0
    package = state["ergebnis"]["datei"]
    _wipe_machine(bestand)
    assert client.post("/api/ecoreps/paket/import", headers=AUTH, json={"pfad": package}).status_code == 200
    _wait()
    state = client.get("/api/ecoreps", headers=AUTH).json()["aufgabe"]
    assert state["fehler"] is None and state["ergebnis"]["fehler"] == []
    assert client.post("/api/ecoreps/paket/import", headers=AUTH, json={"pfad": "/nix.zip"}).status_code == 200
    _wait()
    assert "ZIP-Datei" in jobs.status()["aufgabe"]["fehler"]
    monkeypatch.setattr(app_module, "DEMO", True)
    assert client.post("/api/ecoreps/paket/import", headers=AUTH, json={"pfad": package}).status_code == 400
