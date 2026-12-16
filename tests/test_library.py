"""Kursbibliothek: Bibliotheksordner und Verzeichnis der Dateien (core/library.py)."""

import os
from pathlib import Path

import core
import library
import sync


def _mirror_file(relative: str, text: str = "Inhalt") -> Path:
    path = core.MIRROR_DIR / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_library_dir_is_target_dir_or_none():
    assert library.library_dir({"target_dir": ""}) is None
    assert library.library_dir({"target_dir": "/tmp/Ziel"}) == Path("/tmp/Ziel")
    assert library.DEFAULT_DIR == Path.home() / "StudyHub"


def test_folder_names_match_uploads_and_ecoreps():
    import uploads
    from ecoreps import store

    assert library.UPLOAD_FOLDERS == (uploads.FOLDER, uploads.SUMMARY_FOLDER)
    assert library.ECOREPS_FOLDER == store.FOLDER


def test_source_of_tells_ilias_upload_and_ecoreps_apart():
    assert library.source_of("Statistik/Vorlesung/01.pdf") == "ilias"
    assert library.source_of("Statistik/Eigene Dateien/notiz.pdf") == "upload"
    assert library.source_of("Statistik/Eigene Zusammenfassungen/a.md") == "upload"
    assert library.source_of("Statistik/ecoreps/Kapitel 1.pdf") == "ecoreps"
    assert library.source_of("Statistik/ecoreps.pdf") == "ilias"  # Datei, kein Ordner


def test_scan_records_new_changed_and_removed_files(monkeypatch):
    first = _mirror_file("Statistik/Vorlesung/01 Einführung.pdf", "a")
    _mirror_file("Statistik/Eigene Dateien/notiz.txt", "b")
    _mirror_file("Statistik/.versteckt/x.pdf")
    _mirror_file("Statistik/~$sperre.docx")

    added = library.scan(origin={"Statistik/Vorlesung/01 Einführung.pdf": "https://ilias.example/1"})
    assert added == ["Statistik/Eigene Dateien/notiz.txt", "Statistik/Vorlesung/01 Einführung.pdf"]
    rows = {row["path"]: row for row in library.entries("Statistik")}
    lecture = rows["Statistik/Vorlesung/01 Einführung.pdf"]
    assert (lecture["course"], lecture["source"], lecture["kind"]) == ("Statistik", "ilias", "pdf")
    assert lecture["origin"] == "https://ilias.example/1" and len(lecture["hash"]) == 24
    assert rows["Statistik/Eigene Dateien/notiz.txt"]["source"] == "upload"

    hashed = []
    monkeypatch.setattr(library, "file_hash", lambda path: hashed.append(path.name) or "h" * 24)
    assert library.scan() == [] and hashed == []  # unverändert: kein neuer Hash

    first.write_text("neue Fassung", encoding="utf-8")
    os.utime(first, (first.stat().st_mtime + 100, first.stat().st_mtime + 100))
    (core.MIRROR_DIR / "Statistik/Eigene Dateien/notiz.txt").unlink()
    assert library.scan() == [] and hashed == ["01 Einführung.pdf"]
    assert [row["path"] for row in library.entries()] == ["Statistik/Vorlesung/01 Einführung.pdf"]
    removed = [row for row in library.entries(include_removed=True) if row["removed"]]
    assert [row["path"] for row in removed] == ["Statistik/Eigene Dateien/notiz.txt"]
    assert library.entries("Mathe") == []


def test_rename_folder_moves_entries():
    _mirror_file("Alt/Vorlesung/01.pdf")
    library.scan()
    library.rename_folder("Alt", "Neu")
    assert [(row["path"], row["course"]) for row in library.entries()] == [("Neu/Vorlesung/01.pdf", "Neu")]


def test_renaming_a_course_in_the_app_moves_library_entries():
    import app as app_module

    _mirror_file("Alt/Vorlesung/01.pdf")
    library.scan()
    app_module.rename_app_data("Alt", "Neu")
    assert [row["course"] for row in library.entries()] == ["Neu"]


def test_sync_updates_the_library_index(monkeypatch, tmp_path):
    monkeypatch.setattr(sync, "notify_once_a_day", lambda *args, **kwargs: None)
    monkeypatch.setattr(sync, "notify", lambda *args, **kwargs: None)

    def fake_pferd(config, list_only=False):
        _mirror_file("Statistik/Vorlesung/01.pdf")
        return {"added": {"Statistik/Vorlesung/01.pdf"}, "changed": set(), "entries": [], "new": {}}

    core.save_config({**core.DEFAULT_CONFIG, "uni_id": "ab123", "target_dir": str(tmp_path / "Ziel")})
    monkeypatch.setattr(sync, "run_pferd", fake_pferd)
    sync.run()
    assert [row["path"] for row in library.entries()] == ["Statistik/Vorlesung/01.pdf"]
    assert (tmp_path / "Ziel/Statistik/Vorlesung/01.pdf").exists()
