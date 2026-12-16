"""KI-Einweisung: Fehlerkatalog, Diagnose aus Protokollen, Abgleich-Stand, Lernprofil, Änderungsprotokoll."""

import re
import time
from datetime import datetime

import pytest

import core
import ki_kontext
import markdown_docs

NOW = datetime(2026, 12, 16, 12, 0).timestamp()


def _line(hours_ago: float, text: str) -> str:
    return f"{datetime.fromtimestamp(NOW - hours_ago * 3600):%Y-%m-%d %H:%M:%S}  {text}"


def _log(*lines: str) -> None:
    core.LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    core.LOG_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _mirror(relative: str, text: str = "Inhalt " * 50):
    file = core.MIRROR_DIR / relative
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return file, relative


def test_error_catalog_parses_and_every_pattern_compiles():
    entries = ki_kontext.error_patterns()
    ids = [e["id"] for e in entries]
    assert len(ids) == len(set(ids)) >= 15 and ids[0] == "F01"
    for entry in entries:
        assert entry["titel"] and entry["ursache"] and entry["loesung"], entry["id"]
        if entry["erkennung"]:
            re.compile(entry["erkennung"])
    login = entries[0]
    assert login["erkennung"] == "Anmeldung abgelehnt|Uni-ID oder Passwort falsch"
    assert "neu anmelden" in login["loesung"]


def test_error_catalog_patterns_match_real_log_messages():
    """Die Erkennung trifft die Meldungen, die core/ und server/ tatsächlich schreiben."""
    samples = {
        "F01": "ILIAS: ILIAS-Anmeldung abgelehnt: Uni-ID oder Passwort falsch",
        "F04": "ILIAS: keine Verbindung zu ILIAS",
        "F07": "Noch nicht eingerichtet: in StudyHub mit der Uni-ID anmelden und einen Zielordner wählen.",
        "F10": "Zielordner: Mathe/a.pdf nicht kopiert: [Errno 13] Permission denied",
        "F11": "GoodNotes: GoodNotes nicht gefunden",
        "F13": "Telegram-Bot: HTTP Error 409: Conflict – der Bot wird noch woanders abgefragt (zweite App offen?)",
        "F16": "Markdown: Mathe/kaputt.pdf übersprungen (PDF nicht lesbar: EOF)",
    }
    patterns = {e["id"]: e["erkennung"] for e in ki_kontext.error_patterns()}
    for fid, message in samples.items():
        assert re.search(patterns[fid], message, re.I), fid
    # Erfolgsmeldungen sind keine Fehler
    assert not re.search(patterns["F11"], "GoodNotes: 3 Dateien übergeben")
    assert not re.search(patterns["F12"], "Notion: 2 Einträge angelegt")


def test_last_sync_from_log():
    lines = [_line(30, "ILIAS: abgeglichen, 2 neu, 0 geändert"), _line(29, "Zielordner: 2 Dateien kopiert"),
             _line(1, "ILIAS: keine Verbindung zu ILIAS")]
    sync = ki_kontext.last_sync(lines, NOW)
    assert sync["erfolgreich"] is False and sync["stunden_seit_erfolg"] == 30.0
    assert sync["letzter_erfolg"].endswith("06:00:00")
    assert ki_kontext.last_sync([], NOW)["letzter"] is None


def test_diagnose_finds_recent_errors_and_ignores_old_ones(monkeypatch):
    monkeypatch.setattr(time, "time", lambda: NOW)
    target = core.APP_DIR / "Ziel"
    target.mkdir()
    _mirror("Mathe/Skript.txt")
    _log(_line(24 * 10, "ILIAS: ILIAS-Anmeldung abgelehnt: Uni-ID oder Passwort falsch"),  # zu alt
         _line(3, "ILIAS: abgeglichen, 0 neu, 0 geändert"),
         _line(2, "Telegram-Bot: HTTP Error 409: Conflict – der Bot wird noch woanders abgefragt"),
         _line(1, "ILIAS: ILIAS-Anmeldung abgelehnt: Uni-ID oder Passwort falsch"))
    config = {"uni_id": "max", "target_dir": str(target), "courses": {}}
    files = [(core.MIRROR_DIR / "Mathe/Skript.txt", "Mathe/Skript.txt")]
    result = ki_kontext.diagnose(config, {"crawl_failures": 1}, files, schedule_active=True, now=NOW)

    found = {f["id"]: f for f in result["fehlerbilder"]}
    assert set(found) == {"F01", "F13"} and found["F01"]["treffer"] == 1  # Zeile von vor 10 Tagen zählt nicht
    assert "neu anmelden" in found["F01"]["loesung"]
    checks = {c["name"]: c for c in result["pruefungen"]}
    assert checks["Abgleich"]["status"] == "fehler" and "letzter Erfolg vor 3.0 Stunden" in checks["Abgleich"]["detail"]
    assert checks["Zielordner"]["status"] == "ok" and checks["Hintergrund-Job"]["status"] == "ok"
    assert checks["Fehlversuche in Folge"]["status"] == "warnung" and result["ergebnis"] == "fehler"


def test_diagnose_reads_pferd_log_only_after_a_failed_run():
    core.PFERD_LOG.parent.mkdir(parents=True, exist_ok=True)
    core.PFERD_LOG.write_text("Error Der Login verlangt einen zweiten Faktor\n", encoding="utf-8")
    config = {"uni_id": "max", "target_dir": "", "courses": {}}
    _log(_line(0.5, "ILIAS: abgeglichen, 0 neu, 0 geändert"))
    ok = ki_kontext.diagnose(config, {}, [], schedule_active=None, now=NOW)
    assert ok["fehlerbilder"] == [] and ok["ergebnis"] == "fehler"  # Einrichtung unvollständig
    _log(_line(0.5, "ILIAS: Error Der Login verlangt einen zweiten Faktor"))
    failed = ki_kontext.diagnose(config, {}, [], schedule_active=None, now=NOW)
    f03 = next(f for f in failed["fehlerbilder"] if f["id"] == "F03")
    assert f03["treffer"] == 2  # ILIAS-Sync.log und PFERD-Protokoll


def test_diagnose_in_demo_mode_is_quiet():
    _mirror("Mathe/Skript.txt")
    config = {"uni_id": "demo", "target_dir": str(core.APP_DIR), "courses": {}}
    result = ki_kontext.diagnose(config, {}, [(core.MIRROR_DIR / "Mathe/Skript.txt", "Mathe/Skript.txt")],
                                 schedule_active=None, demo=True)
    assert result["ergebnis"] == "ok" and result["fehlerbilder"] == []


def test_status_counts_markdown_and_never_reads_keyring(monkeypatch):
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda *_: pytest.fail("Schlüsselbund gelesen"))
    files = [_mirror("Mathe/Skript.txt"), _mirror("Mathe/Bild.png", "x"), _mirror("Mathe/Scan.txt", "")]
    markdown_docs.ensure(*files[0])
    markdown_docs.ensure(*files[2])  # fast leer: gilt als Text (nur PDFs gelten als gescannt)
    config = {"uni_id": "max", "target_dir": "", "courses": {"A": {"name": "Mathe", "sync": True},
                                                            "B": {"name": "Alt", "sync": False}}}
    status = ki_kontext.status(config, {"crawl_failures": 0}, files, schedule_active=False, claude_code=True)
    assert status["markdown"] == {"lesbar": 2, "text": 2, "claude": 0, "gescannt": 0, "fehlt": 0}
    assert status["kurse"] == {"bekannt": 2, "synchronisiert": 1} and status["eingerichtet"] is False
    assert status["funktionen"]["claude_code"] is True and status["version"] == ki_kontext.version()
    assert "Schlüsselbund" in status["zugangsdaten"]


def test_guide_lists_real_paths_and_changes():
    config = {"target_dir": "/Users/x/ILIAS"}
    text = ki_kontext.guide(config, demo=True)
    assert text.startswith("# KI-Einweisung") and "Demo-Daten" in text
    assert "| zielordner | `/Users/x/ILIAS` |" in text and "noch keine" in text
    assert "ersetzt den Programmordner vollständig" in text  # Updates löschen lokale Code-Änderungen
    ki_kontext.log_change("Lernplan kompakter", "Abstände verkleinert", "git apply -R p.patch", ["ui/a.css"])
    assert "Lernplan kompakter" in ki_kontext.guide(config)
    entry = ki_kontext.changes_file().read_text(encoding="utf-8")
    assert "- **Dateien:** ui/a.css" in entry and "- **Rückgängig:** git apply -R p.patch" in entry


def test_learning_profile_sections_replace_append_and_backup():
    assert ki_kontext.read_profile()["abschnitte"] == ["Allgemein"]
    ki_kontext.update_profile("Allgemein", "- lernt morgens")
    ki_kontext.update_profile("Statistik I", "- braucht Rechenbeispiele")
    ki_kontext.update_profile("allgemein", "- mag Karten", append=True)
    profile = ki_kontext.read_profile()
    assert profile["abschnitte"] == ["Allgemein", "Statistik I"] and profile["angelegt"]
    assert ki_kontext.read_profile("Allgemein")["inhalt"] == "- lernt morgens\n- mag Karten"
    assert ki_kontext.read_profile("Statistik I")["inhalt"] == "- braucht Rechenbeispiele"
    assert profile["lernprofil"].startswith("# Lernprofil")

    ki_kontext.update_profile("Statistik I", "- ersetzt")
    assert ki_kontext.read_profile("Statistik I")["inhalt"] == "- ersetzt"
    assert ki_kontext.read_profile("Allgemein")["inhalt"] == "- lernt morgens\n- mag Karten"
    assert len(list((ki_kontext.data_dir() / "versionen").glob("lernprofil-*.md"))) == 3

    with pytest.raises(ki_kontext.ProfileError, match="gibt es nicht"):
        ki_kontext.read_profile("Mathe")
    with pytest.raises(ki_kontext.ProfileError):
        ki_kontext.update_profile("# Böse", "x")
    with pytest.raises(ki_kontext.ProfileError, match="zu lang"):
        ki_kontext.update_profile("Lang", "x" * ki_kontext.MAX_PROFILE)


def test_profile_backups_are_capped(monkeypatch):
    monkeypatch.setattr(ki_kontext, "KEEP_VERSIONS", 2)
    for n in range(5):
        ki_kontext.update_profile("Allgemein", f"- {n}")
    assert len(list((ki_kontext.data_dir() / "versionen").glob("lernprofil-*.md"))) == 2


def test_diagnose_old_sync_errors_before_a_success_are_not_warnings():
    """Praxistest: „keine Verbindung“ um 10:00, danach erfolgreich abgeglichen → kein Grund zur Warnung."""
    target = core.APP_DIR / "Ziel"
    target.mkdir()
    _log(_line(5, "ILIAS: keine Verbindung zu ILIAS"), _line(4, "Unerwarteter Fehler:"),
         _line(1, "ILIAS: abgeglichen, 0 neu, 0 geändert"))
    config = {"uni_id": "max", "target_dir": str(target), "courses": {}}
    files = [_mirror("Mathe/Skript.txt")]
    result = ki_kontext.diagnose(config, {"crawl_failures": 0}, files, schedule_active=True, now=NOW)
    found = {f["id"]: f for f in result["fehlerbilder"]}
    assert set(found) == {"F04", "F09"} and not any(f["aktuell"] for f in found.values())
    assert "vermutlich erledigt" in found["F04"]["hinweis"] and result["ergebnis"] == "ok"
