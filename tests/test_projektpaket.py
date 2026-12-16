"""Projektpaket: feste Anker, vollständiges Markdown mit Seiten- und Aufgabenankern, Inhaltsverzeichnis,
Originale, Auffrischen, Abruf per Anker (auch über MCP)."""

import asyncio
import json
import os

import pytest
from mcp.server.mcpserver.exceptions import ToolError

import ai
import core
import mcp_server
import projektpaket
import studyhub

COURSE = "Statistik I"
PAGES = {
    "Vorlesung/03 Hypothesentests.pdf": ["Nullhypothese H0", "", "p-Wert und Signifikanzniveau"],
    "Übungen/Blatt 4.pdf": ["Aufgabe 1\nBerechne den Mittelwert.\nAufgabe 2\na) Stelle H0 auf.\nb) Teste auf 5 %.",
                            "c) Interpretiere das Ergebnis.\nAufgabe 3\nFreiwillig."],
    "Organisation.pdf": ["Klausur am 10.2."],
    "Vorlesung/Einführung.pdf": ["Willkommen"],
}


@pytest.fixture
def course(monkeypatch):
    """Kurs im Spiegel und im Zielordner; Seitentexte statt echter PDFs."""
    target = core.APP_DIR / "Ziel"
    by_path = {}
    for inner, pages in PAGES.items():
        relative = f"{COURSE}/{inner}"
        file = core.MIRROR_DIR / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"%PDF-1.4 " + inner.encode())
        by_path[file] = pages
        copy = target / relative
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(file.read_bytes())
        os.utime(copy, (file.stat().st_atime, file.stat().st_mtime))
    image = core.MIRROR_DIR / COURSE / "Vorlesung/Grafik.png"
    image.write_bytes(b"png")  # nur im Spiegel: kommt als Kopie ins Paket
    monkeypatch.setattr(ai, "extract_pages", lambda path: by_path[path])
    monkeypatch.setattr(ai, "is_scanned", lambda pages, path=None: False)
    config = {"uni_id": "max", "target_dir": str(target), "courses": {}}
    core.save_config(config)
    return config


def test_anchors_use_file_numbers_and_stay_fixed(course):
    files = projektpaket.course_files(COURSE)
    anchors = projektpaket.assign(COURSE, files)
    assert anchors[f"{COURSE}/Vorlesung/03 Hypothesentests.pdf"] == "VL03"
    assert anchors[f"{COURSE}/Vorlesung/Einführung.pdf"] == "VL04"  # ohne Nummer: nächste freie
    assert anchors[f"{COURSE}/Übungen/Blatt 4.pdf"] == "Ü04"
    assert anchors[f"{COURSE}/Organisation.pdf"] == "D01"

    # Neue Datei mit derselben Nummer ändert nichts an den vorhandenen Ankern
    new = core.MIRROR_DIR / COURSE / "Vorlesung/04 Regression.pdf"
    new.write_bytes(b"%PDF")
    again = projektpaket.assign(COURSE, projektpaket.course_files(COURSE))
    assert again[f"{COURSE}/Vorlesung/Einführung.pdf"] == "VL04"
    assert anchors[f"{COURSE}/Vorlesung/Grafik.png"] == "VL05"
    assert again[f"{COURSE}/Vorlesung/04 Regression.pdf"] == "VL06"  # 04 ist vergeben: nächste freie

    projektpaket.rename_folder(COURSE, "Statistik 1")
    store = json.loads(projektpaket.anchors_file().read_text(encoding="utf-8"))
    assert store["Statistik 1"]["Statistik 1/Vorlesung/03 Hypothesentests.pdf"] == "VL03" and COURSE not in store


@pytest.mark.parametrize("text, expected", [
    ("[VL03 · F12]", ("VL03", "S", 12, "")), ("vl3 f12", ("VL03", "S", 12, "")),
    ("[Ü04 · A2b]", ("Ü04", "A", 2, "b")), ("UE4-A2", ("Ü04", "A", 2, "")), ("D01 S3", ("D01", "S", 3, "")),
])
def test_parse_anchor(text, expected):
    assert projektpaket.parse_anchor(text) == expected


def test_build_writes_complete_package(course):
    result = projektpaket.build(COURSE, course)
    package = core.APP_DIR / "Ziel" / COURSE / "Projektpaket"
    assert result["pfad"] == str(package) and result["dateien"] == 5 and result["markdown"] == 4
    assert result["kopiert"] == 1  # Grafik.png fehlt im Zielordner

    lecture = (package / "Markdown/VL03 – 03 Hypothesentests.md").read_text(encoding="utf-8")
    assert "## [VL03 · F1]\n\nNullhypothese H0" in lecture
    assert "## [VL03 · F2]\n\n_(kein Text auf dieser Seite" in lecture  # leere Seite bleibt mit Anker drin
    assert "## [VL03 · F3]\n\np-Wert und Signifikanzniveau" in lecture
    assert "(<../../Vorlesung/03 Hypothesentests.pdf>)" in lecture  # Original im Kursordner

    sheet = (package / "Markdown/Ü04 – Blatt 4.md").read_text(encoding="utf-8")
    assert "## [Ü04 · S1]" in sheet and "### [Ü04 · A2]\nAufgabe 2" in sheet
    assert "#### [Ü04 · A2b]\nb) Teste auf 5 %." in sheet
    assert "## [Ü04 · S2]\n\n#### [Ü04 · A2c]\nc) Interpretiere" in sheet  # Teilaufgabe über Seitengrenze

    index = (package / "INHALT.md").read_text(encoding="utf-8")
    assert index.startswith(f"# Inhaltsverzeichnis: {COURSE}") and "Nichts ist gekürzt" in index
    assert "| VL03 | [03 Hypothesentests](<Markdown/VL03 – 03 Hypothesentests.md>) · Vorlesung | 3 | ja |" in index
    assert "A1, A2, A2a, A2b, A2c, A3" in index
    assert "[Grafik.png](<Originale/Vorlesung/Grafik.png>)" in index
    assert (package / "Originale/Vorlesung/Grafik.png").read_bytes() == b"png"
    assert (package / "STUDYHUB.md").read_text(encoding="utf-8").startswith("> Dieses Projektpaket")
    assert "| VL03 | 03 Hypothesentests | offen |" in (package / "KURS.md").read_text(encoding="utf-8")


def test_build_copies_newer_mirror_version_and_cleans_up(course):
    projektpaket.build(COURSE, course)
    package = core.APP_DIR / "Ziel" / COURSE / "Projektpaket"
    # auf ILIAS geändert: im Kursordner liegt noch die alte Fassung → aktuelle ins Paket
    changed = core.MIRROR_DIR / COURSE / "Organisation.pdf"
    changed.write_bytes(b"%PDF-1.4 neu")
    os.utime(changed, (1, 2_000_000_000))
    (core.MIRROR_DIR / COURSE / "Vorlesung/Grafik.png").unlink()
    own = package / "Markdown/meine Notiz.md"
    own.write_text("eigene Datei ohne Kennung", encoding="utf-8")

    result = projektpaket.build(COURSE, course)
    assert (package / "Originale/Organisation.pdf").read_bytes() == b"%PDF-1.4 neu"
    assert not (package / "Originale/Vorlesung").exists() and own.exists()
    assert result["entfernt"] == 1


def test_build_needs_target_dir_and_refresh_only_touches_existing(course):
    with pytest.raises(projektpaket.PackageError, match="Zielordner"):
        projektpaket.build(COURSE, {**course, "target_dir": ""})
    assert projektpaket.refresh_existing(course) == 0  # noch kein Paket: nichts anlegen
    projektpaket.build(COURSE, course)
    assert projektpaket.refresh_existing(course) == 1


def test_hidden_files_are_still_listed(course):
    studyhub.set_hidden(f"{COURSE}/Organisation.pdf", True)
    index = projektpaket.course_index(COURSE, course)
    assert "Organisation](<" in index and "(in StudyHub ausgeblendet)" in index


def test_get_slide_and_task(course):
    projektpaket.course_index(COURSE, course)
    slide = projektpaket.get_slide("[VL03 · F3]")
    assert slide["text"] == "## [VL03 · F3]\n\np-Wert und Signifikanzniveau" and slide["seiten"] == 3
    around = projektpaket.get_slide("VL03 F2", COURSE, context=1)
    assert around["text"].count("## [VL03") == 3 and "hinweis" in around  # Seite 2 ohne Text

    task = projektpaket.get_task("[Ü04 · A2]")
    assert task["seite"] == 1 and "b) Teste auf 5 %." in task["text"] and "c) Interpretiere" in task["text"]
    assert "Aufgabe 3" not in task["text"]
    part = projektpaket.get_task("Ü04 · A2b")
    assert "b) Teste" in part["text"] and "c) Interpretiere" not in part["text"]
    with pytest.raises(projektpaket.PackageError, match="nicht erkannt"):
        projektpaket.get_task("[Ü04 · A9]")
    with pytest.raises(projektpaket.PackageError, match="unbekannt"):
        projektpaket.get_slide("[VL99 · F1]")
    with pytest.raises(projektpaket.PackageError, match="Seiten"):
        projektpaket.get_slide("[VL03 · F9]")


def _call(name: str, arguments: dict):
    result = asyncio.run(mcp_server.mcp.call_tool(name, arguments))
    text = result.content[0].text
    return json.loads(text) if text.startswith("{") else text


def test_package_tools_over_mcp(course):
    index = _call("get_course_index", {"course": "statistik i"})
    assert "| Ü04 |" in index
    assert _call("get_slide", {"anchor": "[VL03 · F1]"})["text"].endswith("Nullhypothese H0")
    assert "Teste auf 5 %" in _call("get_task", {"anchor": "[Ü04 · A2b]", "course": COURSE})["text"]
    assert _call("build_project_package", {"course": COURSE})["markdown"] == 4
    with pytest.raises(ToolError, match="nicht gefunden"):
        _call("get_course_index", {"course": "Mathe"})
    with pytest.raises(ToolError, match="Anker nicht erkannt"):
        _call("get_slide", {"anchor": "Folie zwölf"})


def test_api_shows_anchors_and_builds_package(course, platform_calls):
    from fastapi.testclient import TestClient

    import app as app_module

    client = TestClient(app_module.app)
    auth = {"x-app-token": "test-token"}
    data = client.get("/api/studyhub", headers=auth).json()
    files = {f["pfad"]: f for d in data["details"].values() for g in d["dokumente"] for f in g["dateien"]}
    assert files[f"{COURSE}/Vorlesung/03 Hypothesentests.pdf"]["anker"] == "VL03"
    assert files[f"{COURSE}/Übungen/Blatt 4.pdf"]["anker"] == "Ü04"

    assert client.post("/api/projektpaket/zeigen", json={"kurs": COURSE}, headers=auth).status_code == 404
    assert client.post("/api/projektpaket", json={"kurs": COURSE}, headers=auth).json()["markdown"] == 4
    assert client.post("/api/projektpaket/zeigen", json={"kurs": COURSE}, headers=auth).json()["ok"]
    assert platform_calls[-1] == ("open_path", str(core.APP_DIR / "Ziel" / COURSE / "Projektpaket"))
    assert client.post("/api/projektpaket", json={"kurs": "Mathe"}, headers=auth).status_code == 404
    assert client.post("/api/projektpaket", json={"kurs": COURSE}).status_code == 403


@pytest.mark.parametrize("relative, prefix", [
    ("K/Vorlesung/03 Bilanz.pdf", "VL"),
    ("K/Übungen/Übung_4.pdf", "Ü"),
    ("K/Übungen/Lösungsfolien Übung_4.pdf", "L"),
    ("K/Tutorien/Tutorium_3.pdf", "T"),
    ("K/Übungen/Zusätzliche Aufgaben_1.pdf", "Ü"),
    ("K/Altklausuren/FiMa_2024_1.pdf", "K"),
    ("K/Klausur/Deckblatt Klausur mit Rundungsregeln.pdf", "D"),
    ("K/Tutorien/Raumauslastung Tutorien.url", "D"),
    ("K/Übungen/Zoom-Link.webloc", "D"),
    ("K/Eigene Dateien/Mitschrift 3.pdf", "E"),
    ("K/Organisation.pdf", "D"),
])
def test_prefix_by_kind(relative, prefix):
    assert projektpaket.prefix_of(relative) == prefix


def test_sheet_numbers_survive_solutions_and_tutorials(monkeypatch):
    """Übung_4, Lösungsfolien Übung_4 und Tutorium_4 teilen sich keine Nummernfolge mehr (Praxistest FIMA)."""
    names = ["Übungen/Übung_1.pdf", "Übungen/Lösungsfolien Übung_1.pdf", "Übungen/Übung_4.pdf",
             "Übungen/Lösungsfolien Übung_4.pdf", "Tutorien/Tutorium_1.pdf", "Klausuren/Klausur 2022_2.pdf",
             "Handout A.zip", "Handout C.zip"]
    files = []
    for name in names:
        file = core.MIRROR_DIR / "Fima" / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"x")
        files.append((file, f"Fima/{name}"))
    anchors = {rel.split("/", 1)[1]: a for rel, a in projektpaket.assign("Fima", files).items()}
    assert anchors == {"Übungen/Übung_1.pdf": "Ü01", "Übungen/Lösungsfolien Übung_1.pdf": "L01",
                       "Übungen/Übung_4.pdf": "Ü04", "Übungen/Lösungsfolien Übung_4.pdf": "L04",
                       "Tutorien/Tutorium_1.pdf": "T01", "Klausuren/Klausur 2022_2.pdf": "K02",
                       "Handout A.zip": "D01", "Handout C.zip": "D02"}  # D fortlaufend, ohne Lücken


def test_old_anchor_rules_are_reassigned_once():
    core.MIRROR_DIR.joinpath("Fima").mkdir(parents=True)
    (core.MIRROR_DIR / "Fima/Tutorium_3.pdf").write_bytes(b"x")
    projektpaket.anchors_file().parent.mkdir(parents=True, exist_ok=True)
    projektpaket.anchors_file().write_text(json.dumps({"Fima": {"Fima/Tutorium_3.pdf": "Ü07"}}), encoding="utf-8")
    assert projektpaket.assign("Fima", projektpaket.course_files("Fima")) == {"Fima/Tutorium_3.pdf": "T03"}
    assert json.loads(projektpaket.anchors_file().read_text(encoding="utf-8"))["_schema"] == projektpaket.SCHEMA


@pytest.mark.parametrize("line, number", [
    ("Aufgabe 1: Annuitätentilgung", 1), ("1. Aufgabe", 1), ("A1: Zinssätze", 1), ("**Aufgabe 3 (6 Punkte)**", 3),
    ("I: Addition mit Matrizen (nach Aufgabe 1.2 aus MWF)", 1), ("II: Multiplikation", 2), ("Exercise 4", 4),
    ("Die Aufgabe 2 zeigt", None), ("Im Jahr 2024", None), ("A. Einleitung", None), ("Ich rechne", None),
])
def test_task_line_patterns(line, number):
    assert projektpaket._task_number(line) == number


def test_repeated_tasks_in_solution_slides_are_continued_not_duplicated():
    pages = {1: "Aufgabe 1\na) Zins\nb) Rente", 2: "Aufgabe 1\na) Lösung Teil 1", 3: "a) Lösung Teil 2\nb) Lösung",
             4: "Aufgabe 2\na) Neu"}
    text, tasks = projektpaket.document_markdown("L04", "K/Übungen/Lösungsfolien Übung_4.pdf", pages, 4, "text", "x")
    assert list(tasks) == ["A1", "A1a", "A1b", "A2", "A2a"]
    assert text.count("#### [L04 · A1a]\n") == 1 and text.count("#### [L04 · A1a] (Fortsetzung)") == 2


def test_get_task_joins_continuations_and_trims_page_tail(course, monkeypatch):
    pages = {core.MIRROR_DIR / COURSE / "Übungen/Lösungsfolien Übung_2.pdf":
             ["A1: Zinssätze\na) Effektivzins von Bank B?", "a) Lösung: 5 %\nb) Rente", "Page 3\nA2: Neu"]}
    original = ai.extract_pages
    monkeypatch.setattr(ai, "extract_pages", lambda path: pages.get(path) or original(path))
    for path in pages:
        path.write_bytes(b"%PDF-1.4 L")
    projektpaket.course_index(COURSE, course)
    part = projektpaket.get_task("[L02 · A1a]", COURSE)
    assert part["seiten_mit_teilen"] == [1, 2]
    assert "Effektivzins" in part["text"] and "Lösung: 5 %" in part["text"] and "Rente" not in part["text"]
    whole = projektpaket.get_task("[L02 · A1]", COURSE)
    assert whole["text"].rstrip().endswith("b) Rente")  # Seite 3 („Page 3“) gehört nicht mehr dazu
