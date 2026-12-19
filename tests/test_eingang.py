"""Baustein „Eingang“: Annehmen, Einordnen durch die KI (ersetzt), Ablegen, Rückgängig, Ordner/ZIP, Lernprofil."""

import io
import zipfile

from fastapi.testclient import TestClient

import ai
import core
import ki_kontext
from app import app
from features import eingang
from features.contract import Context
from features.eingang import logic

AUTH = {"x-app-token": "test-token"}


def _enable() -> None:
    # Schalter direkt setzen: set_enabled startete den Hintergrund-Thread, der hier nicht mitlaufen soll
    core.update_config(lambda c: c.setdefault("features", {}).setdefault("eingang", {}).update(enabled=True))


def _ctx() -> Context:
    import threading

    return Context(data_dir=core.APP_DIR / "eingang", demo=False, stopping=threading.Event(), log=core.log)


def _course(name: str = "FIMA", file: str = "Vorlesung/01 Zahlungsströme.pdf") -> None:
    path = core.MIRROR_DIR / name / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4 test")


def _fake_ai(monkeypatch, answers: dict[str, tuple[str, str, bool]], seen: dict | None = None):
    """answers: Dateiname → (kurs, kategorie, sicher). Liest die Reihenfolge aus dem Prompt."""
    def complete(provider, system, prompt, schema, model):
        if seen is not None:
            seen.update(prompt=prompt, schema=schema, model=model, provider=provider)
        results = []
        for nr, line in enumerate((x for x in prompt.splitlines() if x.startswith("<datei nr=")), 1):
            name = line.split('name="', 1)[1].rsplit('"', 1)[0]
            if name in answers:
                kurs, kategorie, sicher = answers[name]
                results.append({"nr": nr, "kurs": kurs, "kategorie": kategorie, "sicher": sicher, "grund": "Test"})
        return {"ergebnisse": results}

    monkeypatch.setattr(ai, "complete", complete)


def _post(client: TestClient, *files: tuple[str, bytes]):
    return client.post("/api/eingang", headers=AUTH,
                       files=[("files", (name, io.BytesIO(data))) for name, data in files])


def test_sure_files_are_placed_unsure_wait(monkeypatch):
    _course()
    _enable()
    seen: dict = {}
    _fake_ai(monkeypatch, {"Klausur WS23.txt": ("FIMA", "Altklausur", True),
                           "Notizen.txt": ("FIMA", "Sonstiges", False)}, seen)
    client = TestClient(app)
    assert _post(client, ("Klausur WS23.txt", b"Aufgabe 1: Barwert"), ("Notizen.txt", b"irgendwas")).json() == {
        "angenommen": 2, "fehler": []}
    core.save_config({**core.load_config(), "ai_provider": "claude", "abo_standard": True})
    assert eingang.process(_ctx()) == 1
    assert "Aufgabe 1: Barwert" in seen["prompt"] and "Vorlesung/01 Zahlungsströme.pdf" in seen["prompt"]
    assert seen["model"] == "claude-haiku-5-5"
    assert seen["schema"]["properties"]["ergebnisse"]["items"]["properties"]["kurs"]["enum"] == ["Allgemein", "FIMA"]
    assert (core.MIRROR_DIR / "FIMA/Eigene Dateien/Altklausur/Klausur WS23.txt").read_bytes() == b"Aufgabe 1: Barwert"
    view = client.get("/api/eingang", headers=AUTH).json()
    by_name = {e["name"]: e for e in view["eintraege"]}
    assert by_name["Klausur WS23.txt"]["status"] == "abgelegt"
    waiting = by_name["Notizen.txt"]
    assert waiting["status"] == "wartend" and waiting["vorschlag"]["kurs"] == "FIMA"
    assert "Allgemein" in view["kurse"] and "Altklausur" in view["kategorien"]

    # von Hand ablegen, dann rückgängig: die Datei liegt wieder im Eingang, die leere Kategorie verschwindet
    placed = client.post(f"/api/eingang/{waiting['id']}/ablegen", headers=AUTH,
                         json={"kurs": "FIMA", "kategorie": "Übung"}).json()
    assert placed["ziel"]["pfad"] == "FIMA/Eigene Dateien/Übung/Notizen.txt"
    back = client.post(f"/api/eingang/{waiting['id']}/rueckgaengig", headers=AUTH).json()
    assert back["status"] == "wartend" and not (core.MIRROR_DIR / "FIMA/Eigene Dateien/Übung").exists()
    assert client.delete(f"/api/eingang/{waiting['id']}", headers=AUTH).json() == {"ok": True}
    assert not (core.APP_DIR / "eingang/wartend" / waiting["id"]).exists()


def test_general_area_and_learning_profile_hint(monkeypatch):
    _enable()
    _fake_ai(monkeypatch, {"Pomodoro.txt": ("Allgemein", "Lernstrategie", True)})
    client = TestClient(app)
    _post(client, ("Pomodoro.txt", b"25 Minuten lernen, 5 Minuten Pause"))
    eingang.process(_ctx())
    assert (core.MIRROR_DIR / "Allgemein/Eigene Dateien/Lernstrategie/Pomodoro.txt").exists()
    profile = ki_kontext.read_profile()["lernprofil"]
    assert profile.count(logic.PROFILE_MARK) == 2  # ein Verweis (allgemein und je Kurs), nicht je Datei
    _post(client, ("Pomodoro.txt", b"zweite Fassung"))
    eingang.process(_ctx())
    assert (core.MIRROR_DIR / "Allgemein/Eigene Dateien/Lernstrategie/Pomodoro (2).txt").exists()
    assert ki_kontext.read_profile()["lernprofil"] == profile


def test_ai_failure_leaves_files_waiting(monkeypatch):
    _course()
    _enable()

    def broken(*args, **kwargs):
        raise ai.AIError("kein Schlüssel")

    monkeypatch.setattr(ai, "complete", broken)
    client = TestClient(app)
    _post(client, ("Blatt 3.txt", b"Aufgabe"))
    assert eingang.process(_ctx()) == 0
    entry = client.get("/api/eingang", headers=AUTH).json()["eintraege"][0]
    assert entry["status"] == "wartend" and entry["vorschlag"] is None and "kein Schlüssel" in entry["fehler"]


def test_zip_keeps_structure_and_only_course_is_chosen(monkeypatch):
    _course()
    _enable()
    _fake_ai(monkeypatch, {"ecoreps-FIMA.zip": ("FIMA", "Skript", True)})
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("Kapitel 1/01.01 Zahlungsströme.txt", "Inhalt")
    client = TestClient(app)
    _post(client, ("ecoreps-FIMA.zip", buffer.getvalue()))
    eingang.process(_ctx())
    assert (core.MIRROR_DIR / "FIMA/Eigene Dateien/ecoreps-FIMA/Kapitel 1/01.01 Zahlungsströme.txt").exists()
    entry = client.get("/api/eingang", headers=AUTH).json()["eintraege"][0]
    assert entry["ziel"]["kategorie"] == "" and entry["art"] == "ordner"
    assert client.post(f"/api/eingang/{entry['id']}/rueckgaengig", headers=AUTH).status_code == 400


def test_rejects_unknown_types_and_courses():
    _enable()
    client = TestClient(app)
    assert _post(client, ("tool.exe", b"MZ")).status_code == 400
    _post(client, ("a.txt", b"x"))
    entry = client.get("/api/eingang", headers=AUTH).json()["eintraege"][0]
    assert client.post(f"/api/eingang/{entry['id']}/ablegen", headers=AUTH,
                       json={"kurs": "../x", "kategorie": "Skript"}).status_code == 400
    assert client.post(f"/api/eingang/{entry['id']}/ablegen", headers=AUTH,
                       json={"kurs": "Allgemein", "kategorie": "Quatsch"}).status_code == 400


def test_switched_off_inbox_answers_404():
    assert TestClient(app).get("/api/eingang", headers=AUTH).status_code == 404


def test_schema_is_strict():
    schema = logic.schema(["Allgemein", "FIMA"])
    item = schema["properties"]["ergebnisse"]["items"]
    assert schema["additionalProperties"] is False and item["additionalProperties"] is False
    assert set(item["required"]) == set(item["properties"])
