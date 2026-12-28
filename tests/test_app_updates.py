import base64
import hashlib
import json
import os
import shutil
import subprocess
import time
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import app_updates as updates
from app_platform.update_helper import swap_with_rollback


@pytest.fixture
def signed(monkeypatch, tmp_path):
    key = Ed25519PrivateKey.generate()
    monkeypatch.setattr(updates, "PUBLIC", key.public_key().public_bytes_raw().hex())
    monkeypatch.setattr(updates, "installed", lambda: True)
    monkeypatch.setattr(updates, "access", lambda: "demo")
    monkeypatch.setattr(updates, "startup", True)
    monkeypatch.setattr(updates, "message", "")
    monkeypatch.setattr(updates, "notice", "")
    monkeypatch.setattr(updates, "latest", {})
    monkeypatch.setattr(updates, "FOLDER", tmp_path)
    monkeypatch.setattr(updates, "sequence", lambda: 31)
    props = dict(
        build="a" * 40, sequence="32", version="1.2.1", news="Updates", checksum=hashlib.sha256(b"zip").hexdigest()
    )
    props["signature"] = base64.b64encode(key.sign(json.dumps(props, sort_keys=True).encode())).decode()
    meta = dict(
        id=updates.FILE,
        trashed=False,
        name="StudyHub-Startpaket.zip",
        properties=props,
        sha256Checksum=props["checksum"],
    )
    monkeypatch.setattr(updates, "fetch", lambda token, download=False: b"zip" if download else meta)
    return meta


def test_tampering(signed):
    assert updates.verify(signed)["version"] == "1.2.1"
    signed["properties"]["news"] = "Falsch"
    with pytest.raises(InvalidSignature):
        updates.verify(signed)


def test_no_downgrade(signed, monkeypatch):
    monkeypatch.setattr(updates, "sequence", lambda: 33)
    assert not updates.check()["update"]


def test_last_minute_sync_or_exam(signed, monkeypatch):
    updates.check()
    calls = []
    mock = SimpleNamespace(
        prepare_update=lambda *_: calls.append("ready"), launch_update=lambda *_: calls.append("install")
    )
    monkeypatch.setattr(updates.app_platform, "backend", mock)
    monkeypatch.setattr(updates, "restart", lambda: calls.append("restart"))
    monkeypatch.setattr(updates, "busy", lambda: bool(calls))
    updates.install("demo", updates.latest)
    assert calls == ["ready"]


def test_wait_for_exam(signed):
    p = updates.core.APP_DIR / "reader/probeklausuren.json"
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps({"Kurs": {"ende": time.time() + 300, "abgegeben": False}}))
    assert updates.active_exam()


def test_auto_opt_in(signed, monkeypatch):
    called = []
    monkeypatch.setattr(updates, "install", lambda *a: called.append(True))
    updates.action("start")
    assert not called
    updates.action("on")
    monkeypatch.setattr(updates, "startup", True)
    updates.action("start")
    updates.action("start")
    assert called == [True]
    updates.action("later", "a" * 40)
    monkeypatch.setattr(updates, "startup", True)
    updates.action("start")
    assert called == [True]


def test_rollback():
    versions = ["alt", "neu"]

    def swap(*args):
        versions.reverse()

    def fail():
        assert versions[0] == "neu"
        raise RuntimeError

    with pytest.raises(RuntimeError):
        swap_with_rollback(None, None, fail, swap)
    assert versions[0] == "alt"


def test_reject_wrong_zip(signed, monkeypatch):
    updates.check()
    monkeypatch.setattr(updates, "busy", lambda: False)
    monkeypatch.setattr(updates, "restart", lambda: pytest.fail("Neustart"))
    monkeypatch.setattr(updates, "fetch", lambda *a: b"falsch")
    with pytest.raises(ValueError, match="Prüfsumme"):
        updates.install("demo", updates.latest)


def test_no_update_credentials(signed, monkeypatch):
    monkeypatch.setattr(updates, "access", lambda: None)
    state = updates.action("start")
    assert not state["connected"] and not state["running"] and not state["update"]


def test_cancel_connection(signed, monkeypatch):
    monkeypatch.setattr(updates.update_auth, "connect", lambda *args: False)
    assert "abgebrochen" in updates.action("connect")["message"]
    assert not updates.mutex.locked()


def test_no_download_while_busy(signed, monkeypatch):
    updates.check()
    monkeypatch.setattr(updates, "busy", lambda: True)
    monkeypatch.setattr(updates, "restart", lambda: pytest.fail("Neustart"))
    monkeypatch.setattr(updates, "fetch", lambda *a: pytest.fail("Download"))
    updates.install("demo", updates.latest)
    assert "Abgleich" in updates.message


def test_permission(signed):
    signed["capabilities"] = {"canDownload": True}
    assert updates.allowed("demo")
    signed["capabilities"]["canDownload"] = False
    assert not updates.allowed("demo")
    signed["capabilities"]["canDownload"] = True
    signed["trashed"] = True
    assert not updates.allowed("demo")


def test_wait_for_grading(signed):
    folder = updates.core.APP_DIR / "reader"
    folder.mkdir(exist_ok=True)
    (folder / "probeklausuren.json").write_text("{}")
    with updates.core.locked(folder / "auswertung-beispiel"):
        assert updates.active_exam()
    assert not updates.active_exam()


def test_no_empty_update_offer(signed, monkeypatch):
    # {} wäre in JavaScript wahr: Die Karte bot allen mit aktueller Fassung ein leeres Update an.
    monkeypatch.setattr(updates, "sequence", lambda: 32)
    state = updates.action("check")
    assert state["update"] is None
    assert state["message"] == "StudyHub ist aktuell."


def test_install_when_already_current(signed, monkeypatch):
    monkeypatch.setattr(updates, "sequence", lambda: 32)
    monkeypatch.setattr(updates, "install", lambda *a: pytest.fail("Installation"))
    state = updates.action("install")
    assert state["update"] is None and state["notice"] == "StudyHub ist aktuell."
    assert not updates.action("check")["notice"]
    monkeypatch.setattr(updates, "access", lambda: None)
    state = updates.action("install")
    assert not state["connected"] and not state["running"] and "Google-Verbindung" in state["notice"]


def test_newer_release_since_check(signed, monkeypatch):
    called = []
    monkeypatch.setattr(updates, "install", lambda token, fields: called.append(fields["version"]))
    monkeypatch.setattr(updates, "latest", dict(build="b" * 40, version="1.2.0"))
    state = updates.action("install", "b" * 40)
    assert not called
    assert state["update"]["version"] == "1.2.1" and "1.2.1" in state["message"]
    updates.action("install", state["update"]["build"])
    assert called == ["1.2.1"]


def test_install_names_reason(signed, monkeypatch):
    logs = []
    monkeypatch.setattr(updates.core, "log", logs.append)
    monkeypatch.setattr(updates, "busy", lambda: False)
    monkeypatch.setattr(updates, "restart", lambda: pytest.fail("Neustart"))
    build = updates.check()["update"]["build"]
    meta = updates.fetch("demo")
    monkeypatch.setattr(updates, "fetch", lambda token, download=False: b"falsch" if download else meta)
    assert "Prüfung nicht bestanden" in updates.action("install", build)["message"]
    assert logs == ["App-Update: ValueError Prüfsumme"]

    def offline(*args):
        raise urllib.error.URLError("https://geheim.example")

    monkeypatch.setattr(updates, "fetch", offline)
    assert "Keine Verbindung" in updates.action("install", build)["message"]
    assert "geheim" not in str(logs)
    assert not updates.mutex.locked()


def test_failed_update_is_reported_once(signed):
    file = updates.FOLDER / "update-result"
    file.write_text("Update fehlgeschlagen. Bitte die Installation prüfen.", encoding="utf-8")
    assert "fehlgeschlagen" in updates.action("start")["notice"]
    assert not file.exists() and not updates.action("start")["notice"]
    file.write_text("Update fehlgeschlagen.", encoding="utf-8")
    os.utime(file, (0, 0))
    assert not updates.action("start")["notice"]
    file.write_text("StudyHub wurde aktualisiert.", encoding="utf-8")
    assert not updates.action("start")["notice"]


def test_update_card():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js fehlt")
    root = Path(__file__).resolve().parent.parent
    run = subprocess.run([node, "--test", "tests/js/updates.test.cjs"], cwd=root, capture_output=True, text=True)
    assert run.returncode == 0, run.stdout
