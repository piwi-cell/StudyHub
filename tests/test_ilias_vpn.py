import io
from datetime import datetime
from urllib.request import HTTPCookieProcessor, HTTPSHandler

import pytest

import app
import core
import ilias_vpn
import sync


def test_window():
    for day, expected in [("2026-12-22", False), ("2026-12-23", True), ("2027-01-10", True), ("2027-01-11", False)]:
        assert ilias_vpn.holiday(datetime.fromisoformat(day)) is expected


def test_notice():
    notice = "ILIAS ist <b>nur noch</b> über das Uni-VPN erreichbar"
    assert ilias_vpn.classify(core.ILIAS_URL, notice) == "vpn"
    assert ilias_vpn.classify("https://www.uni-mannheim.de/it/services-anleitungen/vpn/", "") == "vpn"
    assert ilias_vpn.classify(core.ILIAS_URL, "Only accessible on campus or with VPN") == "vpn"
    assert ilias_vpn.classify("https://uni-mannheim.de.example.org", notice) == "unknown"
    assert ilias_vpn.classify(core.ILIAS_URL, "VPN instructions <a href='login.php'>") == "open"
    assert ilias_vpn.classify(core.ILIAS_URL, "Maintenance") == "unknown"


def test_probe_reaches_login_server(monkeypatch):
    """Im VPN endet die Weiterleitung am Anmeldeserver: braucht certifi (HARICA) und Sitzungscookies."""
    handlers = []

    class Response(io.BytesIO):
        status = 200
        url = "https://idp.uni-mannheim.de/idp/profile/SAML2/Redirect/SSO"

    class Opener:
        def open(self, url, timeout):
            assert url == core.ILIAS_URL
            return Response(b'<input name="j_username">')

    def fake_build(*args):
        handlers.extend(args)
        return Opener()

    loaded = []
    original = ilias_vpn.ssl.SSLContext.load_verify_locations

    def load(self, cafile=None, capath=None, cadata=None):
        loaded.append(cafile)
        return original(self, cafile, capath, cadata)

    monkeypatch.setattr(ilias_vpn.ssl.SSLContext, "load_verify_locations", load)
    monkeypatch.setattr(ilias_vpn, "build_opener", fake_build)
    assert ilias_vpn.probe() == "open"
    assert any(isinstance(handler, HTTPCookieProcessor) for handler in handlers)
    assert any(isinstance(handler, HTTPSHandler) for handler in handlers)
    assert ilias_vpn.certifi.where() in loaded


def test_tls_context_still_verifies():
    context = ilias_vpn._tls_context()
    assert context.check_hostname and context.verify_mode == ilias_vpn.ssl.CERT_REQUIRED


def test_pause_retry(monkeypatch, tmp_path):
    core.save_config({**core.DEFAULT_CONFIG, "uni_id": "test", "target_dir": str(tmp_path)})
    core.update_state(lambda state: state.update(published={"test.pdf": 12}))
    responses = iter(["vpn", "unknown", "open"])
    monkeypatch.setattr(ilias_vpn, "probe", lambda: next(responses))
    monkeypatch.setattr(sync, "write_pferd_config", lambda _: tmp_path / "test.cfg")
    called = []

    def fake(*args, **kwargs):
        called.append(True)
        raise sync.CrawlFailed("Test", login=False)

    monkeypatch.setattr(sync.subprocess, "run", fake)
    sync.run()
    sync.run(retry_vpn=True)
    state = core.load_state()
    assert state["vpn_pending"] and not called
    assert state["published"] == {"test.pdf": 12} and not state["crawl_failures"]
    monkeypatch.setattr(ilias_vpn, "probe", lambda: "open")
    sync.run(retry_vpn=True)
    assert called == [True]
    assert not core.load_state().get("vpn_pending")
    assert core.load_state()["crawl_failures"] == 1
    sync.run(retry_vpn=True)
    assert called == [True]


def test_account_keeps_password(monkeypatch):
    monkeypatch.setattr(ilias_vpn, "probe", lambda: "vpn")
    app.keyring.set_password(core.KEYCHAIN_SERVICE, "test", "alt")
    with pytest.raises(app.HTTPException) as exc:
        app.account(app.Account(uni_id="test", password="neu"))
    assert exc.value.status_code == 503
    assert app.keyring.get_password(core.KEYCHAIN_SERVICE, "test") == "alt"


def test_success_resumes_once(monkeypatch, tmp_path):
    core.save_config({**core.DEFAULT_CONFIG, "uni_id": "test", "target_dir": str(tmp_path)})
    core.update_state(lambda state: state.update(vpn_pending=True))
    calls = []

    def fetch(config):
        calls.append(True)
        return dict(added=[], changed=[], new={})

    monkeypatch.setattr(sync, "run_pferd", fetch)
    monkeypatch.setattr(sync, "publish", lambda *args: [])
    sync.run(retry_vpn=True)
    sync.run(retry_vpn=True)
    assert not core.load_state().get("vpn_pending") and calls == [True]


def test_worker_only_retries_pending_when_idle(monkeypatch):
    from unittest.mock import Mock

    stopping = Mock()
    stopping.wait.side_effect = [False, False, False, True]
    monkeypatch.setattr(app, "_stopping", stopping)
    monkeypatch.setattr(app, "_index_wake", Mock())
    monkeypatch.setattr(core, "load_state", Mock(side_effect=[{}, {"vpn_pending": True}, {"vpn_pending": True}]))
    monkeypatch.setattr(app, "sync_running", Mock(side_effect=[True, False]))
    run = Mock()
    monkeypatch.setattr(sync, "run", run)
    app.vpn_retry_worker()
    run.assert_called_once_with(retry_vpn=True)
    stopping.wait.assert_called_with(120)
