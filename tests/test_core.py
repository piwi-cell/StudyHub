"""Kern: Kursnamen, Einstellungen, Kopieren in den Zielordner, Statuszeile."""

import json
import os
import subprocess
import sys
import threading
import unicodedata
from pathlib import Path

import cli
import core
import courses
import sync


def test_short_name_strips_codes_and_semester():
    assert courses.short_name("ACC 300 Introduction to Financial Accounting [V] (HWS 2026)") == \
        "Introduction to Financial Accounting"
    assert courses.short_name("[V]") == "[V]"  # nichts übrig: Originaltitel behalten


def test_suggest_groups_duplicates_and_exclusions():
    entries = [
        {"title": "MAN 301 Marketing [V] (HWS 2026)", "url": "https://x/crs/1"},
        {"title": "MAN 301 Marketing [1. PG] (HWS 2026)", "url": "https://x/grp/2"},
        {"title": "License Information", "url": "https://x/crs/3"},
    ]
    known = {"Alt": {"name": "Marketing", "sync": True, "url": "", "group": False}}
    new = courses.suggest(entries, known)
    assert new["MAN 301 Marketing [V] (HWS 2026)"]["name"] == "Marketing (2)"  # "Marketing" ist belegt
    assert new["MAN 301 Marketing [1. PG] (HWS 2026)"]["group"] is True
    assert new["License Information"]["sync"] is False


def test_safe_folder_name():
    assert courses.safe_folder_name("  A/B   C ") == "A-B C"
    assert courses.safe_folder_name("   ") == "Kurs"


def test_config_roundtrip_keeps_defaults():
    core.save_config({"uni_id": "mmuster"})
    config = core.load_config()
    assert config["uni_id"] == "mmuster"
    assert config["interval_minutes"] == 30


def test_nfc_normalizes_macos_filenames():
    decomposed = unicodedata.normalize("NFD", "Übung")
    assert decomposed != "Übung"
    assert core.nfc(decomposed) == "Übung"


def _mirror_file(relative: str, text: str = "x"):
    path = core.MIRROR_DIR / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_publish_copies_new_keeps_existing_and_versions_updates(tmp_path):
    target = tmp_path / "Ziel"
    config, state = {"target_dir": str(target)}, {"published": {}}
    _mirror_file("Kurs/neu.pdf")
    (target / "Kurs").mkdir(parents=True)
    (target / "Kurs/selbst.pdf").write_text("eigene Notizen", encoding="utf-8")
    _mirror_file("Kurs/selbst.pdf", "von ILIAS")

    copied = sync.publish(config, state)
    assert ("Kurs/neu.pdf", False) in copied
    assert (target / "Kurs/selbst.pdf").read_text(encoding="utf-8") == "eigene Notizen"  # nie überschreiben

    changed = _mirror_file("Kurs/neu.pdf", "neue Fassung")
    os.utime(changed, (changed.stat().st_mtime + 100, changed.stat().st_mtime + 100))
    copied = sync.publish(config, state)
    assert copied == [("Kurs/neu.pdf", True)]
    assert any("aktualisiert" in p.name for p in (target / "Kurs").iterdir())


def test_last_sync_line_shows_message():
    core.LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    core.LOG_FILE.write_text("2026-10-24 09:55:13  ILIAS: abgeglichen, 2 neu, 0 geändert\n", encoding="utf-8")
    assert cli.last_sync_line() == "2026-10-24 09:55 · abgeglichen, 2 neu, 0 geändert"


def _old_job(schedule, interval, program):
    import dataclasses

    return dataclasses.replace(schedule._job(interval), program=program)


def test_schedule_refresh_moves_app_job_to_this_installation(platform_calls):
    import app_platform
    import schedule

    assert schedule.refresh(30) is False  # kein Job: nichts tun
    app_platform.install_job(_old_job(schedule, 30, ("/alt/.venv/bin/python", "/alt/core/sync.py", "--scheduled")))
    platform_calls.clear()
    assert schedule.refresh(30) is True
    assert app_platform.job_current(schedule._job(30))
    assert platform_calls == [("write_job", schedule.LABEL), ("reload_job", schedule.LABEL)]  # nicht neu einschalten
    assert schedule.refresh(30) is False  # schon aktuell


def test_schedule_refresh_keeps_paused_and_terminal_jobs(platform_calls):
    import app_platform
    import schedule

    app_platform.write_job(_old_job(schedule, 60, ("/alt/.venv/bin/python", "/alt/core/sync.py", "--scheduled")))
    assert schedule.refresh(60) is True
    assert ("reload_job", schedule.LABEL) not in platform_calls  # angehalten bleibt angehalten

    terminal = _old_job(schedule, 30, ("/x/venv/bin/python", "/x/ILIAS-Sync/app/sync.py"))
    app_platform.write_job(terminal)
    assert schedule.refresh(30) is False
    assert app_platform.job_current(terminal)


def test_sync_messages_point_to_the_app_not_the_terminal(monkeypatch, capsys):
    """Der Abgleich läuft aus der App und ihrem Hintergrund-Job: kein Verweis auf „ilias-sync …“."""
    messages = []
    monkeypatch.setattr(sync, "notify_once_a_day", lambda key, title, text, details="": messages.append(text))
    monkeypatch.setattr(sync, "notify", lambda title, text, details="", icon="": messages.append(text))

    core.save_config({**core.DEFAULT_CONFIG, "uni_id": "", "target_dir": ""})
    sync.run()
    assert "in StudyHub mit der Uni-ID anmelden" in capsys.readouterr().out  # core.log schreibt auf stdout

    def login_failed(config, list_only=False):
        raise sync.CrawlFailed("Error Login", login=True)

    core.save_config({**core.DEFAULT_CONFIG, "uni_id": "ab123", "target_dir": "/tmp/ziel"})
    monkeypatch.setattr(sync, "run_pferd", login_failed)
    sync.run()

    def new_course(config, list_only=False):
        return {"added": set(), "changed": set(), "entries": [], "new": {"X": {"name": "Statistik", "sync": True}}}

    monkeypatch.setattr(sync, "run_pferd", new_course)
    monkeypatch.setattr(sync, "publish", lambda config, state: [])
    sync.run()
    assert len(messages) == 2 and "Einstellungen › ILIAS-Zugang" in messages[0] and "unter Kurse" in messages[1]
    assert not any("ilias-sync" in text or "Terminal" in text for text in messages)


def test_sync_progress_exists_only_while_running(monkeypatch):
    seen = {}

    def fake_pferd(config, list_only=False):
        seen["progress"] = sync.read_progress()
        return {"added": set(), "changed": set(), "entries": [], "new": {}}

    core.save_config({**core.DEFAULT_CONFIG, "uni_id": "ab123", "target_dir": "/tmp/ziel"})
    monkeypatch.setattr(sync, "run_pferd", fake_pferd)
    monkeypatch.setattr(sync, "publish", lambda config, state: [])
    sync.run()
    assert seen["progress"]["phase"] == "anmelden" and seen["progress"]["text"].startswith("Anmeldung bei ILIAS · 0:0")
    assert not sync.PROGRESS_FILE.exists() and sync.read_progress() is None


def test_sync_progress_text_counts_courses_and_time(monkeypatch):
    import time

    core.save_json(sync.PROGRESS_FILE, {"phase": "kurse", "total": 8, "done": 3, "started": time.time() - 80.5})
    assert sync.read_progress()["text"] == "3 von 8 Kursen fertig · 1:20"
    sync.PROGRESS_FILE.write_text("kaputt", encoding="utf-8")
    assert sync.read_progress() is None


def test_pferd_runner_counts_finished_courses(monkeypatch, tmp_path):
    """Kursübersicht → Anzahl gewählter Kurse; Ende einer Kursseite → ein Kurs fertig (ohne Netz, ohne PFERD-Lauf)."""
    import asyncio
    import dataclasses
    import importlib
    import json
    import sys

    import PFERD.__main__
    from PFERD.auth.keyring import KeyringAuthenticator
    from PFERD.auth.tfa import TfaAuthenticator
    from PFERD.crawl import http_crawler
    from PFERD.crawl.ilias import ilias_web_crawler, shibboleth_login
    from PFERD.crawl.ilias.kit_ilias_html import IliasPage

    # Der Runner patcht PFERD beim Import: alles nach dem Test zurücksetzen
    for owner, name in [(shibboleth_login.ShibbolethLogin, "login"), (shibboleth_login, "_post"),
                        (ilias_web_crawler.IliasWebCrawler, "_crawl_url"),
                        (ilias_web_crawler.IliasWebCrawler, "_crawl_ilias_page"), (IliasPage, "get_child_elements"),
                        (http_crawler.HttpCrawler, "__init__"), (KeyringAuthenticator, "credentials"),
                        (TfaAuthenticator, "password")]:
        monkeypatch.setattr(owner, name, getattr(owner, name))
    progress = tmp_path / "fortschritt.json"
    selection = tmp_path / "auswahl.json"
    selection.write_text(json.dumps({
        "courses": {"STA 100 Statistik I": {"name": "Statistik I", "sync": True},
                    "MIK 100 Mikro": {"name": "Mikro", "sync": False}},
        "include_new": False, "list_only": False, "discovered": str(tmp_path / "gefunden.json"),
        "progress": str(progress),
    }), encoding="utf-8")
    monkeypatch.setenv("ILIAS_SYNC_SELECTION", str(selection))
    monkeypatch.setattr(PFERD.__main__, "main", lambda: None)
    monkeypatch.delitem(sys.modules, "pferd_runner", raising=False)
    runner = importlib.import_module("pferd_runner")

    @dataclasses.dataclass
    class Element:
        name: str
        url: str

    class Overview:
        def _is_course_overview_page(self):
            return True

    elements = [Element("STA 100 Statistik I", "https://x/crs_1"), Element("MIK 100 Mikro", "https://x/crs_2")]
    monkeypatch.setattr(runner, "_original_children", lambda _page: elements)
    chosen = runner._children_with_course_selection(Overview())
    assert [e.name for e in chosen] == ["Statistik I"]
    assert json.loads(progress.read_text(encoding="utf-8")) == {"phase": "kurse", "total": 1, "done": 0}

    async def crawled(*_args, **_kwargs):
        return None

    monkeypatch.setattr(runner, "_original_crawl_page", crawled)
    asyncio.run(runner._crawl_page_counting_courses(None, "https://x/ordner", Element("Ordner", "https://x/f")))
    assert json.loads(progress.read_text(encoding="utf-8"))["done"] == 0  # Unterordner zählt nicht
    for _ in range(2):  # wiederholte Seite zählt nur einmal
        asyncio.run(runner._crawl_page_counting_courses(None, "https://x/crs_1", chosen[0], None))
    assert json.loads(progress.read_text(encoding="utf-8"))["done"] == 1


def test_sync_keeps_settings_changed_while_it_runs(monkeypatch):
    """Regression: _run speicherte bei neuen Kursen die Konfiguration vom Start des Abgleichs und überschrieb so,
    was zwischendurch in der App geändert wurde (Abgleich dauert Minuten)."""
    core.save_config({**core.DEFAULT_CONFIG, "uni_id": "ab123", "target_dir": "/tmp/ziel",
                      "courses": {"A": {"name": "Analysis", "sync": True}}})

    def slow_pferd(config, list_only=False):
        changed = core.load_config()  # Nutzer ändert in der App Zielordner und Kurs A
        changed["target_dir"] = "/tmp/neu"
        changed["courses"]["A"]["sync"] = False
        core.save_config(changed)
        return {"added": set(), "changed": set(), "entries": [], "new": {"X": {"name": "Statistik", "sync": True}}}

    published = {}

    def fake_publish(config, state):
        published["target"] = config["target_dir"]
        return []

    monkeypatch.setattr(sync, "run_pferd", slow_pferd)
    monkeypatch.setattr(sync, "publish", fake_publish)
    monkeypatch.setattr(sync, "notify", lambda *args, **kwargs: None)
    sync.run()
    config = core.load_config()
    assert config["target_dir"] == "/tmp/neu" and config["courses"]["A"]["sync"] is False
    assert config["courses"]["X"] == {"name": "Statistik", "sync": True}  # neuer Kurs trotzdem gespeichert
    assert published["target"] == "/tmp/neu"  # Dateien gehen in den neuen Zielordner


def _python_in_fresh_process(home):
    """core.PYTHON wie im launchd-Job: frischer Prozess ohne ILIAS_SYNC_PYTHON."""
    import subprocess
    import sys
    from pathlib import Path
    env = {k: v for k, v in os.environ.items() if k != "ILIAS_SYNC_PYTHON"} | {"ILIAS_SYNC_HOME": str(home)}
    core_dir = Path(core.__file__).resolve().parent
    result = subprocess.run([sys.executable, "-c", "import core; print(core.PYTHON)"], cwd=core_dir, env=env,
                            capture_output=True, text=True, timeout=60, check=True)
    return result.stdout.strip()


def test_scheduled_job_falls_back_to_own_python_without_legacy_venv(tmp_path):
    """Regression: launchd startet sync.py mit dem .venv der App; ohne altes venv zeigte PYTHON ins Leere."""
    import sys
    assert _python_in_fresh_process(tmp_path) == sys.executable


def test_legacy_venv_still_used_when_present(tmp_path):
    legacy = tmp_path / "venv/bin/python"
    legacy.parent.mkdir(parents=True)
    legacy.write_text("", encoding="utf-8")
    assert _python_in_fresh_process(tmp_path) == str(legacy)


# --- Parallele Schreibvorgänge (Abgleich, App, MCP) -----------------------------------------------------------


def _bump(config: dict) -> None:
    config["zaehler"] = config.get("zaehler", 0) + 1


def test_update_config_loses_nothing_across_threads():
    core.save_config(dict(core.DEFAULT_CONFIG))
    threads = [threading.Thread(target=lambda: [core.update_config(_bump) for _ in range(40)]) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert core.load_config()["zaehler"] == 320


def test_update_config_loses_nothing_across_processes():
    """Wie Hintergrund-Abgleich und App: getrennte Prozesse, dieselbe config.json."""
    core.save_config(dict(core.DEFAULT_CONFIG))
    code = ("import core\n"
            "for _ in range(40):\n"
            "    core.update_config(lambda c: c.update(zaehler=c.get('zaehler', 0) + 1))\n")
    env = {**os.environ, "ILIAS_SYNC_HOME": str(core.APP_DIR), "PYTHONPATH": str(core.CODE_DIR)}
    workers = [subprocess.Popen([sys.executable, "-c", code], env=env) for _ in range(4)]
    assert [worker.wait(timeout=60) for worker in workers] == [0, 0, 0, 0]
    assert core.load_config()["zaehler"] == 160


def test_update_state_and_update_json_are_locked_too(tmp_path):
    core.save_state(dict(core.DEFAULT_STATE))
    progress = tmp_path / "fortschritt.json"

    def work(number: int) -> None:
        for step in range(30):
            core.update_state(lambda state: state.update(crawl_failures=state["crawl_failures"] + 1))
            core.update_json(progress, {f"t{number}-{step}": True})

    threads = [threading.Thread(target=work, args=(n,)) for n in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert core.load_state()["crawl_failures"] == 150
    assert len(json.loads(progress.read_text(encoding="utf-8"))) == 150


def test_save_json_uses_own_temp_file_and_never_leaves_half_files(tmp_path):
    """Früher teilten sich alle Schreiber config.tmp: Der zweite fand sie beim Umbenennen nicht mehr."""
    path = tmp_path / "daten.json"
    core.save_json(path, {"n": -1})
    errors, stop = [], threading.Event()

    def write(number: int) -> None:
        try:
            for step in range(100):
                core.save_json(path, {"n": number, "schritt": step, "fuellung": "x" * 20_000})
        except Exception as error:  # noqa: BLE001 (jeder Fehler zählt)
            errors.append(error)

    def read() -> None:
        while not stop.is_set():
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except ValueError as error:  # halb geschrieben
                errors.append(error)

    reader = threading.Thread(target=read)
    reader.start()
    writers = [threading.Thread(target=write, args=(n,)) for n in range(4)]
    for thread in writers:
        thread.start()
    for thread in writers:
        thread.join()
    stop.set()
    reader.join()
    assert errors == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["daten.json"]
    assert oct(path.stat().st_mode & 0o777) == "0o644"


def test_save_json_removes_temp_file_on_error(tmp_path):
    path = tmp_path / "daten.json"
    try:
        core.save_json(path, {"nicht serialisierbar": object()})
    except TypeError:
        pass
    assert list(tmp_path.iterdir()) == []


def test_locked_is_reentrant_and_keeps_lock_file_hidden():
    with core.locked(core.CONFIG_FILE), core.locked(core.STATE_FILE):
        with core.locked(core.CONFIG_FILE):
            core.update_config(_bump)  # verschachtelt: darf nicht hängen
        core.update_state(lambda state: None)
    assert core.load_config()["zaehler"] == 1
    assert (core.APP_DIR / ".config.json.lock").exists()
    assert not any(Path(name).suffix == ".tmp" for name in os.listdir(core.APP_DIR))
