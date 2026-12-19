"""Eigene Dateien hochladen: Ablage, Grenzen (Kurs, Dateityp, Name, Größe), Sichtbarkeit in der App."""

import pytest
from fastapi.testclient import TestClient

import core
import uploads
from app import app

AUTH = {"x-app-token": "test-token"}


@pytest.fixture
def client(tmp_path):
    target = tmp_path / "Ziel"
    core.save_config({"uni_id": "demo", "target_dir": str(target),
                      "courses": {"MAT 100 Analysis [V] (HWS 2026)": {"name": "Analysis", "sync": True}}})
    return TestClient(app), target


def _post(client, files, course="Analysis", headers=AUTH):
    return client.post("/api/upload", data={"course": course}, files=[("files", f) for f in files], headers=headers)


def test_upload_lands_in_own_folder_and_target(client):
    http, target = client
    response = _post(http, [("Mitschrift.pdf", b"%PDF-1.4 meine Notizen", "application/pdf")])
    assert response.status_code == 200
    assert response.json() == {"saved": ["Analysis/Eigene Dateien/Mitschrift.pdf"], "errors": []}
    assert (core.MIRROR_DIR / "Analysis/Eigene Dateien/Mitschrift.pdf").read_bytes() == b"%PDF-1.4 meine Notizen"
    assert (target / "Analysis/Eigene Dateien/Mitschrift.pdf").exists()  # gleich in den Zielordner kopiert
    files = http.get("/api/files", headers=AUTH).json()["files"]
    assert files[0]["course"] == "Analysis" and files[0]["folder"] == "Eigene Dateien"


def test_upload_without_target_dir_stays_in_mirror(tmp_path, monkeypatch):
    """Vor der Wahl des Zielordners nichts kopieren: Path("") wäre das Arbeitsverzeichnis der App."""
    monkeypatch.chdir(tmp_path)
    core.save_config({"uni_id": "demo", "target_dir": "",
                      "courses": {"MAT 100 Analysis [V] (HWS 2026)": {"name": "Analysis", "sync": True}}})
    response = TestClient(app).post("/api/summaries", json={"kurs": "Analysis", "titel": "Notiz", "text": "Hallo"},
                                    headers=AUTH)
    assert response.status_code == 200
    assert (core.MIRROR_DIR / "Analysis/Eigene Zusammenfassungen/Notiz.md").exists()
    assert not any(tmp_path.iterdir())
    assert core.load_state()["published"] == {}  # nach der Wahl des Zielordners wird alles kopiert


def test_duplicates_are_never_overwritten(client):
    http, _ = client
    _post(http, [("Blatt.pdf", b"eins", "application/pdf")])
    second = _post(http, [("Blatt.pdf", b"zwei", "application/pdf")]).json()["saved"]
    assert second == ["Analysis/Eigene Dateien/Blatt (2).pdf"]
    assert (core.MIRROR_DIR / "Analysis/Eigene Dateien/Blatt.pdf").read_bytes() == b"eins"


def test_rejects_unknown_course_and_needs_token(client):
    http, _ = client
    assert _post(http, [("a.pdf", b"x", "application/pdf")], headers={}).status_code == 403
    response = _post(http, [("a.pdf", b"x", "application/pdf")], course="../../etc")
    assert response.status_code == 400 and "Unbekannter Kurs" in response.json()["detail"]
    assert not any(core.APP_DIR.rglob("a.pdf"))


@pytest.mark.parametrize("name", ["installer.command", "skript.sh", "Programm.app", "makro.docm", ".versteckt.pdf"])
def test_rejects_executable_or_hidden_files(client, name):
    http, _ = client
    response = _post(http, [(name, b"echo hallo", "application/octet-stream")])
    assert response.status_code == 400
    assert not (core.MIRROR_DIR / "Analysis/Eigene Dateien" / name).exists()


def test_path_in_filename_is_stripped(client):
    http, _ = client
    saved = _post(http, [("../../../config.pdf", b"x", "application/pdf")]).json()["saved"]
    assert saved == ["Analysis/Eigene Dateien/config.pdf"]


def test_partial_success_and_limits(client, monkeypatch):
    http, _ = client
    monkeypatch.setattr(uploads, "MAX_BYTES", 10)
    response = _post(http, [("klein.txt", b"ok", "text/plain"), ("gross.pdf", b"x" * 50, "application/pdf"),
                            ("leer.pdf", b"", "application/pdf")]).json()
    assert response["saved"] == ["Analysis/Eigene Dateien/klein.txt"]
    assert len(response["errors"]) == 2 and any("100 MB" in e for e in response["errors"])
    assert not list((core.MIRROR_DIR / "Analysis/Eigene Dateien").glob(".*"))  # keine Reste


def test_own_summary_written_and_uploaded_shows_as_topic(client):
    http, target = client
    _post(http, [("Folie.pdf", b"%PDF-1.4", "application/pdf")])  # Material, damit der Kurs Dateien hat
    text = "# Kapitel 3\n- **Barwert**: heutiger Wert\n<script>x</script>"
    r = http.post("/api/summaries", headers=AUTH, json={"kurs": "Analysis", "titel": "Renten", "text": text})
    assert r.json() == {"ok": True, "pfad": "Analysis/Eigene Zusammenfassungen/Renten.md"}
    assert (target / "Analysis/Eigene Zusammenfassungen/Renten.md").read_text(encoding="utf-8") == text
    upload = http.post("/api/upload", data={"course": "Analysis", "art": "zusammenfassung"}, headers=AUTH,
                       files=[("files", ("Notizen.txt", b"Meine Notizen", "text/plain"))])
    assert upload.json()["saved"] == ["Analysis/Eigene Zusammenfassungen/Notizen.txt"]

    details = http.get("/api/studyhub", headers=AUTH).json()["details"]["analysis"]
    eigene = {t["titel"]: t for t in details["themen"] if t.get("eigene")}
    assert set(eigene) == {"Renten", "Notizen"}
    assert eigene["Renten"]["kernidee"] == ("<b>Kapitel 3</b><br>• <b>Barwert</b>: heutiger Wert<br>"
                                            "&lt;script&gt;x&lt;/script&gt;")
    assert eigene["Notizen"]["quelle"] == "Meine Zusammenfassung · Notizen.txt"
    # Lernhilfen, keine Lernplan-Einträge
    eintraege = [e["id"] for k in details["lernplan"]["kapitel"] for e in k["eintraege"]]
    assert eintraege == ["Analysis/Eigene Dateien/Folie.pdf"]

    for bad in ({"kurs": "Analysis", "titel": " ", "text": "x"}, {"kurs": "Analysis", "titel": "T", "text": " "},
                {"kurs": "Gibt es nicht", "titel": "T", "text": "x"}):
        assert http.post("/api/summaries", headers=AUTH, json=bad).status_code == 400
    # Pfadteile im Titel bleiben im Ordner
    sneaky = http.post("/api/summaries", headers=AUTH, json={"kurs": "Analysis", "titel": "../x", "text": "x"})
    assert sneaky.json()["pfad"] == "Analysis/Eigene Zusammenfassungen/x.md"
    assert http.post("/api/upload", data={"course": "Analysis", "art": "system"}, headers=AUTH,
                     files=[("files", ("a.txt", b"x", "text/plain"))]).status_code == 422


def test_upload_by_path_from_native_dialog(client, tmp_path):
    http, target = client
    source = tmp_path / "Downloads" / "Skript Kapitel 2.pdf"
    source.parent.mkdir()
    source.write_bytes(b"%PDF-1.4 Kapitel 2")
    (tmp_path / "Downloads" / "start.command").write_text("echo", encoding="utf-8")
    body = {"course": "Analysis", "paths": [str(source), str(tmp_path / "fehlt.pdf"),
                                            str(tmp_path / "Downloads" / "start.command")]}
    r = http.post("/api/upload/paths", json=body, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["saved"] == ["Analysis/Eigene Dateien/Skript Kapitel 2.pdf"]
    assert len(r.json()["errors"]) == 2 and "fehlt.pdf: nicht gefunden" in r.json()["errors"]
    assert (target / "Analysis/Eigene Dateien/Skript Kapitel 2.pdf").read_bytes() == b"%PDF-1.4 Kapitel 2"
    assert source.exists()  # Original bleibt, wo es ist
    nothing = http.post("/api/upload/paths", json={"course": "Analysis", "paths": []}, headers=AUTH)
    assert nothing.status_code == 400
    assert http.post("/api/upload/paths", json=body).status_code == 403


def test_import_tree_from_folder_and_zip(client, tmp_path):
    """Eigener Download (Takeout) mit Gliederung: Unterlagen in den Spiegel, Videos nur in den Zielordner."""
    import zipfile
    http, target = client
    quelle = tmp_path / "ecoreps-FIMA"
    (quelle / "01 Zinsen").mkdir(parents=True)
    (quelle / "01 Zinsen/01.01 Zahlungsströme.pdf").write_bytes(b"%PDF-1.4 a")
    (quelle / "01 Zinsen/Video 1.mp4").write_bytes(b"\x00video")
    (quelle / ".DS_Store").write_bytes(b"x")
    (quelle / "setup.exe").write_bytes(b"MZ")
    r = http.post("/api/import/takeout", json={"course": "Analysis", "path": str(quelle)}, headers=AUTH).json()
    assert (r["dokumente"], r["videos"], r["vorhanden"]) == (1, 1, 0)
    assert r["fehler"] == ["setup.exe: Dateityp wird nicht übernommen"]
    pdf = core.MIRROR_DIR / "Analysis/Eigene Dateien/ecoreps-FIMA/01 Zinsen/01.01 Zahlungsströme.pdf"
    assert pdf.read_bytes() == b"%PDF-1.4 a"
    assert (target / "Analysis/Videos/ecoreps-FIMA/01 Zinsen/Video 1.mp4").read_bytes() == b"\x00video"
    assert not (core.MIRROR_DIR / "Analysis/Eigene Dateien/ecoreps-FIMA/01 Zinsen/Video 1.mp4").exists()
    # veröffentlicht
    assert (target / "Analysis/Eigene Dateien/ecoreps-FIMA/01 Zinsen/01.01 Zahlungsströme.pdf").exists()

    again = http.post("/api/import/takeout", json={"course": "Analysis", "path": str(quelle)}, headers=AUTH).json()
    assert (again["dokumente"], again["videos"], again["vorhanden"]) == (0, 0, 2)

    archiv = tmp_path / "Mitschriften.zip"
    with zipfile.ZipFile(archiv, "w") as z:
        z.writestr("Woche 1/Notizen.md", "# Hallo")
        z.writestr("../../boese.pdf", "%PDF")
        z.writestr("__MACOSX/._Notizen.md", "x")
    r = http.post("/api/import/takeout", json={"course": "Analysis", "path": str(archiv)}, headers=AUTH).json()
    assert r["dokumente"] == 1
    notizen = core.MIRROR_DIR / "Analysis/Eigene Dateien/Mitschriften/Woche 1/Notizen.md"
    assert notizen.read_text(encoding="utf-8") == "# Hallo"
    assert not list(tmp_path.glob("boese.pdf")) and not list(core.MIRROR_DIR.rglob("boese.pdf"))

    fremd = {"course": "Fremd", "path": str(quelle)}
    assert http.post("/api/import/takeout", json=fremd, headers=AUTH).status_code == 400
    assert http.post("/api/import/takeout", json={"course": "Analysis", "path": str(tmp_path / "fehlt")},
                     headers=AUTH).status_code == 400
    assert http.post("/api/import/takeout", json={"course": "Analysis", "path": str(quelle)}).status_code == 403


def test_recategorize_moves_file_and_state(tmp_path):
    from fastapi.testclient import TestClient

    import studyhub
    from app import app
    auth = {"x-app-token": "test-token"}
    core.save_config({"uni_id": "demo", "target_dir": str(tmp_path / "Ziel"),
                      "courses": {"MAT 100 Analysis [V] (HWS 2026)": {"name": "Analysis", "sync": True}}})
    alt = "Analysis/Eigene Dateien/Skript/Taschenrechner.pdf"
    (core.MIRROR_DIR / alt).parent.mkdir(parents=True, exist_ok=True)
    (core.MIRROR_DIR / alt).write_bytes(b"%PDF-1.4")
    studyhub.set_state(alt, status="erledigt")
    client = TestClient(app)

    assert "Organisatorisches" in client.get("/api/studyhub", headers=auth).json()["kategorien"]
    neu = "Analysis/Eigene Dateien/Organisatorisches/Taschenrechner.pdf"
    r = client.patch("/api/studyhub/kategorie", headers=auth, json={"pfad": alt, "kategorie": "Organisatorisches"})
    assert r.json() == {"ok": True, "pfad": neu}
    assert (core.MIRROR_DIR / neu).exists() and not (core.MIRROR_DIR / alt).exists()
    assert not (core.MIRROR_DIR / "Analysis/Eigene Dateien/Skript").exists()  # leere Kategorie aufgeräumt
    assert studyhub.load_state()[neu]["status"] == "erledigt"

    for body in ({"pfad": neu, "kategorie": "Quatsch"}, {"pfad": "Analysis/Vorlesung/x.pdf", "kategorie": "Skript"}):
        (core.MIRROR_DIR / "Analysis/Vorlesung").mkdir(parents=True, exist_ok=True)
        (core.MIRROR_DIR / "Analysis/Vorlesung/x.pdf").write_bytes(b"%PDF-1.4")
        assert client.patch("/api/studyhub/kategorie", headers=auth, json=body).status_code == 400
