"""Ereignisse (core/events.py): Warteschlange, Meldungen aus Kursbibliothek und Abgleich, Zustellung an Bausteine."""

import os
import time

import pytest
from test_features import _feature, registry  # noqa: F401  (Fixture)

import core
import events
import features
import library
import sync
from features.contract import ContractError


def _mirror_file(relative: str, text: str = "Inhalt"):
    path = core.MIRROR_DIR / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_new_consumer_starts_now_and_acks_what_it_read():
    events.emit("abgleich.fertig", {"neu": 1, "kopiert": 1})
    assert events.fetch("probe") == ([], 1)  # nichts von vorher
    events.emit("datei.neu", {"path": "K/a.pdf", "course": "K", "source": "ilias"})
    events.emit("abgleich.fertig", {"neu": 1, "kopiert": 0})
    found, last = events.fetch("probe", {"datei.neu"})
    assert [(e["kind"], e["path"]) for e in found] == [("datei.neu", "K/a.pdf")] and last == 3
    assert events.fetch("probe", {"datei.neu"})[0]  # ohne ack bleibt es offen
    events.ack("probe", last)
    assert events.fetch("probe") == ([], 3)
    events.ack("probe", 1)  # zurück geht es nicht
    assert events.fetch("probe") == ([], 3)
    with pytest.raises(ValueError):
        events.emit("datei.irgendwas", {})


def test_reset_and_prune():
    events.fetch("probe")
    events.emit("abgleich.fertig", {"neu": 0, "kopiert": 0})
    events.reset("probe")
    assert events.fetch("probe")[0] == []
    with events.connect() as db:
        db.execute("UPDATE events SET created = ?", (time.time() - 31 * 86400,))
    assert events.prune() == 1


def test_library_scan_reports_changes_but_not_the_first_fill():
    first = _mirror_file("Statistik/Vorlesung/01.pdf", "a")
    _mirror_file("Statistik/Vorlesung/02.pdf", "b")
    library.scan()  # Erstbefüllung: keine Flut von datei.neu
    events.fetch("probe")
    assert events.fetch("probe")[0] == []

    _mirror_file("Statistik/Eigene Dateien/notiz.txt")
    first.write_text("neu", encoding="utf-8")
    os.utime(first, (first.stat().st_mtime + 100, first.stat().st_mtime + 100))
    (core.MIRROR_DIR / "Statistik/Vorlesung/02.pdf").unlink()
    library.scan()
    found, last = events.fetch("probe")
    assert [(e["kind"], e["path"], e.get("source")) for e in found] == [
        ("datei.neu", "Statistik/Eigene Dateien/notiz.txt", "upload"),
        ("datei.geaendert", "Statistik/Vorlesung/01.pdf", "ilias"),
        ("datei.entfernt", "Statistik/Vorlesung/02.pdf", None)]
    events.ack("probe", last)

    os.utime(first, (first.stat().st_mtime + 100, first.stat().st_mtime + 100))  # nur die Zeit
    _mirror_file("Statistik/Vorlesung/02.pdf", "b")  # wieder da
    library.scan()
    assert [(e["kind"], e["path"]) for e in events.fetch("probe")[0]] == [("datei.neu", "Statistik/Vorlesung/02.pdf")]


def test_sync_reports_when_it_is_done(monkeypatch, tmp_path):
    monkeypatch.setattr(sync, "notify_once_a_day", lambda *args, **kwargs: None)
    monkeypatch.setattr(sync, "notify", lambda *args, **kwargs: None)
    _mirror_file("Statistik/Vorlesung/01.pdf")
    library.scan()
    events.fetch("probe")

    def fake_pferd(config, list_only=False):
        _mirror_file("Statistik/Vorlesung/02.pdf")
        return {"added": {"Statistik/Vorlesung/02.pdf"}, "changed": set(), "entries": [], "new": {}}

    core.save_config({**core.DEFAULT_CONFIG, "uni_id": "ab123", "target_dir": str(tmp_path / "Ziel")})
    monkeypatch.setattr(sync, "run_pferd", fake_pferd)
    sync.run()
    found = events.fetch("probe")[0]
    assert [e["kind"] for e in found] == ["datei.neu", "abgleich.fertig"]
    assert (found[1]["neu"], found[1]["kopiert"]) == (1, 2)


def test_events_reach_active_features_only(registry, capsys):  # noqa: F811
    seen = []

    def handler(ctx, event):
        if event["path"].endswith("kaputt.pdf"):
            raise RuntimeError("Absicht")
        seen.append((ctx.data_dir.name, event["kind"], event["path"]))

    registry.append(_feature(events={"datei.neu": handler}))
    probe = registry[0]
    assert features.deliver_events() == 0  # aus: legt nicht einmal einen Zeiger an
    features.set_enabled(probe, True)
    events.emit("datei.neu", {"path": "K/kaputt.pdf", "course": "K", "source": "ilias"})
    events.emit("abgleich.fertig", {"neu": 2, "kopiert": 0})
    events.emit("datei.neu", {"path": "K/b.pdf", "course": "K", "source": "ilias"})
    assert features.deliver_events() == 2
    assert seen == [("probe", "datei.neu", "K/b.pdf")]
    assert "Probe: Ereignis datei.neu nicht verarbeitet (Absicht)" in capsys.readouterr().out
    assert features.deliver_events() == 0  # alles bestätigt, auch der Fehlschlag

    features.set_enabled(probe, False)
    events.emit("datei.neu", {"path": "K/c.pdf", "course": "K", "source": "ilias"})
    assert features.deliver_events() == 0
    features.set_enabled(probe, True)  # was in der Aus-Zeit kam, wird nicht nachgeliefert
    assert features.deliver_events() == 0 and len(seen) == 1


def test_unknown_event_kind_breaks_the_contract():
    with pytest.raises(ContractError, match="unbekannte Ereignisse"):
        features.validate([_feature(events={"datei.weg": lambda ctx, event: None})])
