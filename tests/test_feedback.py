import io
import json
import shutil
import subprocess
import urllib.error
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as server
import feedback

AUTH = {"x-app-token": server.TOKEN}


@pytest.fixture
def client():
    return TestClient(server.app)


def _sent(monkeypatch, error=None):
    requests = []

    def urlopen(request, timeout):
        requests.append(request)
        if error:
            raise error
        return io.BytesIO(b"{}")

    monkeypatch.setattr(feedback.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(server, "DEMO", False)
    return requests


def test_feedback_sends_only_text_contact_and_version(client, monkeypatch):
    requests = _sent(monkeypatch)
    response = client.post("/api/feedback", headers=AUTH, json={"text": "  Mir fehlt X  ", "contact": "a@b.de"})
    assert response.status_code == 200
    assert requests[0].full_url == feedback.URL + "/v1/feedback"
    assert json.loads(requests[0].data) == {"text": "Mir fehlt X", "kontakt": "a@b.de", "version": server.app_version()}


def test_feedback_needs_token_and_text(client, monkeypatch):
    requests = _sent(monkeypatch)
    assert client.post("/api/feedback", json={"text": "x"}).status_code == 403
    assert client.post("/api/feedback", headers=AUTH, json={"text": "   "}).status_code == 400
    assert client.post("/api/feedback", headers=AUTH, json={"text": "x" * 4001}).status_code == 422
    assert not requests


def test_feedback_is_not_sent_in_demo_mode(client, monkeypatch):
    requests = _sent(monkeypatch)
    monkeypatch.setattr(server, "DEMO", True)
    assert client.post("/api/feedback", headers=AUTH, json={"text": "x"}).status_code == 400
    assert not requests


@pytest.mark.parametrize("error, message", [
    (urllib.error.URLError("offline"), "Keine Verbindung"),
    (urllib.error.HTTPError("u", 429, "", {}, None), "morgen"),
    (urllib.error.HTTPError("u", 503, "", {}, None), "antwortet gerade nicht"),
])
def test_feedback_failure_is_explained(client, monkeypatch, error, message):
    _sent(monkeypatch, error)
    response = client.post("/api/feedback", headers=AUTH, json={"text": "x"})
    assert response.status_code == 502 and message in response.json()["detail"]


def test_feedback_service():
    node = shutil.which("node")
    probe = node and subprocess.run([node, "-e", "require('node:sqlite')"], capture_output=True)
    if not node or probe.returncode:
        pytest.skip("Node.js mit node:sqlite fehlt")
    root = Path(__file__).resolve().parent.parent
    command = [node, "--test", "tests/js/feedback-dienst.test.cjs"]
    run = subprocess.run(command, cwd=root, capture_output=True, text=True)
    assert run.returncode == 0, run.stdout
