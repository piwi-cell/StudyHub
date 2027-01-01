"""Uni-VPN: ein Ersatzprogramm spielt den Cisco-Client in einem echten Pseudo-Terminal."""
import sys

import keyring
import pytest
from fastapi.testclient import TestClient

import app
import core
import ilias_vpn
import sync
import uni_vpn

HEADERS = {"x-app-token": "test-token"}
SECRET = "geheim-äß$1"

FAKE = r'''#!@PYTHON@
import pathlib, sys
here = pathlib.Path(__file__).parent
mode = (here / "mode").read_text()
status = here / "connected"
def out(text): sys.stdout.write(text); sys.stdout.flush()
def ask(text):
    out(text)
    answer = sys.stdin.readline().rstrip("\n")
    with open(here / "answers", "a", encoding="utf-8") as log: log.write(answer + "\n")
    return answer
sys.stdin.reconfigure(encoding="utf-8")
if sys.argv[1] == "state":
    out("  >> state: Unbekannt\n  >> state: " + ("Verbunden" if status.exists() else "Verbindung getrennt") + "\n")
    sys.exit()
(here / "argv").write_text(" ".join(sys.argv[1:]))
out("  >> state: Verbindung getrennt\n  >> contacting host\n")
if mode == "frage":
    ask("Untrusted certificate. Connect anyway? [y/n]: ")
    sys.exit()
english = mode == "englisch"
out("    0) WebVPN\n" + ("" if mode == "ohne-gruppe" else "    1) WebVPN-Split\n"))
ask("Group: [WebVPN] " if english else "Gruppe: [WebVPN] ")
ask("\nUsername: [jemand] " if english else "\nBenutzername: [jemand] ")
ask("\nPassword: " if english else "\nKennwort: ")
if mode == "falsch":
    out("\n  >> Anmeldung fehlgeschlagen.\n")
    ask("Kennwort: ")
    sys.exit()
status.touch()
out("\n  >> state: " + ("Connected" if english else "Verbunden") + "\n")
'''


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Ersatzprogramm mit wählbarem Verhalten; answers() liefert, was die App eingetippt hat."""
    program = tmp_path / "vpn"
    program.write_text(FAKE.replace("@PYTHON@", sys.executable), encoding="utf-8")
    program.chmod(0o755)
    (tmp_path / "mode").write_text("ok")
    monkeypatch.setattr(uni_vpn, "CLI", program)
    core.save_config({**core.DEFAULT_CONFIG, "uni_id": "test", "target_dir": str(tmp_path), "vpn_auto": True})
    keyring.set_password(core.KEYCHAIN_SERVICE, "test", SECRET)
    yield tmp_path
    for account in ("test", uni_vpn.PASSWORD_ACCOUNT):
        if keyring.get_password(core.KEYCHAIN_SERVICE, account):
            keyring.delete_password(core.KEYCHAIN_SERVICE, account)


def answers(folder):
    path = folder / "answers"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


@pytest.mark.parametrize("mode", ["ok", "englisch"])
def test_connects(client, platform_calls, mode):
    (client / "mode").write_text(mode)
    uni_vpn.connect(core.load_config())
    assert uni_vpn.connected()
    assert answers(client) == ["1", "test", SECRET]
    assert (client / "argv").read_text() == f"connect {uni_vpn.HOST}"  # Passwort nie als Argument sichtbar
    assert ("quit_program", uni_vpn.GUI) in platform_calls
    uni_vpn.connect(core.load_config())  # steht schon: keine weitere Anmeldung
    assert len(answers(client)) == 3


def test_own_vpn_password_wins(client):
    keyring.set_password(core.KEYCHAIN_SERVICE, uni_vpn.PASSWORD_ACCOUNT, "nur-vpn")
    uni_vpn.connect(core.load_config())
    assert answers(client)[-1] == "nur-vpn"


def test_rejected_sends_password_once_and_stops(client):
    (client / "mode").write_text("falsch")
    assert not uni_vpn.connect_automatically(core.load_config())
    assert answers(client).count(SECRET) == 1
    config = core.load_config()
    assert config["vpn_auto"] is False and "abgelehnt" in config["vpn_fehler"]
    assert not uni_vpn.connect_automatically(config)
    assert answers(client).count(SECRET) == 1
    assert SECRET not in core.CONFIG_FILE.read_text(encoding="utf-8")


@pytest.mark.parametrize("mode", ["frage", "ohne-gruppe"])
def test_unknown_question_never_gets_the_password(client, mode):
    (client / "mode").write_text(mode)
    with pytest.raises(uni_vpn.NeedsAttention):
        uni_vpn.connect(core.load_config())
    assert not [answer for answer in answers(client) if answer]


def test_timeout_keeps_automatic(client, monkeypatch):
    monkeypatch.setattr(uni_vpn, "_dialog", lambda *args: (_ for _ in ()).throw(uni_vpn.VPNError("Zeit")))
    assert not uni_vpn.connect_automatically(core.load_config())
    assert core.load_config()["vpn_auto"] is True
    monkeypatch.setattr(uni_vpn, "connect", lambda config: pytest.fail("zu früh erneut versucht"))
    assert not uni_vpn.connect_automatically(core.load_config())


def test_off_by_default(client, monkeypatch):
    assert core.DEFAULT_CONFIG["vpn_auto"] is False
    monkeypatch.setattr(uni_vpn, "connect", lambda config: pytest.fail("nicht eingeschaltet"))
    assert not uni_vpn.connect_automatically({**core.load_config(), "vpn_auto": False})


def test_sync_connects_then_continues(client, monkeypatch):
    monkeypatch.setattr(ilias_vpn, "probe", lambda: "open" if uni_vpn.connected() else "vpn")
    called = []

    def fake(command, **kwargs):
        called.append(command)
        raise sync.CrawlFailed("Test", login=False)

    monkeypatch.setattr(sync, "write_pferd_config", lambda _: client / "test.cfg")
    original = sync.subprocess.run
    monkeypatch.setattr(sync.subprocess, "run", lambda command, **options: (
        original if command[0] == str(uni_vpn.CLI) else fake)(command, **options))
    sync.run()
    assert len(called) == 1 and not core.load_state().get("vpn_pending")


def test_api(client, monkeypatch):
    monkeypatch.setattr(app, "DEMO", False)
    api = TestClient(app.app, headers=HEADERS)
    assert TestClient(app.app).post("/api/vpn/connect").status_code in (401, 403)
    assert api.post("/api/vpn/connect").json()["ok"] is True
    settings = api.patch("/api/settings", json={"vpn_password": "nur-vpn"}).json()
    assert settings["has_vpn_password"] and "nur-vpn" not in str(settings)
    assert api.patch("/api/settings", json={"vpn_password": ""}).json()["has_vpn_password"] is False
    assert api.patch("/api/settings", json={"vpn_auto": False}).json()["vpn_auto"] is False
    assert api.patch("/api/settings", json={"vpn_auto": True}).json()["vpn_auto"] is True


def test_api_status(client, monkeypatch):
    monkeypatch.setattr(app, "DEMO", False)
    api = TestClient(app.app, headers=HEADERS)
    assert TestClient(app.app).get("/api/vpn/status").status_code in (401, 403)
    assert api.get("/api/vpn/status").json() == {"verbunden": False}
    assert api.post("/api/vpn/connect").json()["ok"] is True
    assert api.get("/api/vpn/status").json() == {"verbunden": True}
    monkeypatch.setattr(app, "DEMO", True)
    assert api.get("/api/vpn/status").json() == {"verbunden": False}


def test_api_reports_rejection(client, monkeypatch):
    monkeypatch.setattr(app, "DEMO", False)
    (client / "mode").write_text("falsch")
    answer = TestClient(app.app, headers=HEADERS).post("/api/vpn/connect")
    assert answer.status_code == 503 and "abgelehnt" in answer.json()["detail"]
    assert core.load_config()["vpn_auto"] is False
