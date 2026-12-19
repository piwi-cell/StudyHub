"""Reader: Fragen zur Seite und Bewertung. Nie ein echter KI-Aufruf: ai.complete wird ersetzt."""

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

import ai
import core
import markdown_docs
from app import app
from features.reader import logic

AUTH = {"x-app-token": "test-token"}
DOC = "Statistik/Vorlesung/07 Tests.pdf"
PAGES = "".join(f"## Seite {n}\nInhalt von Seite {n}\n\n" for n in range(1, 9))


@pytest.fixture(autouse=True)
def switched_on():
    core.save_config({**core.load_config(), "features": {"reader": {"enabled": True}}})


@pytest.fixture
def doc(monkeypatch):
    path = core.MIRROR_DIR / DOC
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4 test")
    monkeypatch.setattr(markdown_docs, "ensure", lambda p, r, **kw: (PAGES, "text"))
    return DOC


@pytest.fixture
def fake_ai(monkeypatch):
    calls = []

    def complete(provider, system, prompt, schema=None, model=None):
        calls.append({"provider": provider, "prompt": prompt, "schema": schema, "model": model})
        if schema is logic.QUESTIONS_SCHEMA:
            return {"fragen": [{"frage": "Was ist H0?", "seite": 7}, {"frage": "Was ist <b>H1</b>?", "seite": 99}]}
        n = prompt.count("<frage nr=")
        return {"bewertung": [{"urteil": "richtig" if i == 0 else "komisch", "rueckmeldung": "ok",
                               "musterantwort": "S. 7"} for i in range(n)]}

    monkeypatch.setattr(ai, "complete", complete)
    return calls


def test_material_stops_at_the_current_page_and_checks_range():
    text, first, total = logic.material_upto(PAGES, 5)
    assert first == 1 and total == 8 and "Seite 5" in text and "Seite 6" not in text
    with pytest.raises(ai.AIError, match="hat 8 Seiten"):
        logic.material_upto(PAGES, 9)
    with pytest.raises(ai.AIError, match="keine Seiten"):
        logic.material_upto("Nur Text", 1)


def test_long_material_keeps_only_the_last_pages(monkeypatch):
    monkeypatch.setattr(logic, "MAX_CHARS", 80)
    text, first, _ = logic.material_upto(PAGES, 8)
    assert first > 1 and "Seite 8" in text and "Seite 1\n" not in text


def test_claude_runs_on_sonnet_other_providers_keep_their_model():
    assert logic.model_for(ai.CLAUDE_ABO, "claude-opus-5-5") == "claude-sonnet-5-5"
    assert logic.model_for("claude", None) == "claude-sonnet-5-5"
    assert logic.model_for("openai", "gpt-x") == "gpt-x"


def test_questions_use_pages_up_to_n_and_clamp_the_source_page(doc, fake_ai):
    client = TestClient(app)
    answer = client.post("/api/reader/fragen", headers=AUTH, json={"pfad": doc, "seite": 7, "anzahl": 2})
    assert answer.status_code == 200
    data = answer.json()
    assert data["seiten"] == "5–7" and data["seitenzahl"] == 8
    assert data["fragen"] == [{"frage": "Was ist H0?", "seite": 7}, {"frage": "Was ist <b>H1</b>?", "seite": 7}]
    prompt = fake_ai[0]["prompt"]
    assert fake_ai[0]["model"] == "claude-sonnet-5-5"  # Standardanbieter in Tests: Claude-Abo
    assert "Seite 7" in prompt and "Seite 8" not in prompt and "genau 2 Verständnisfragen" in prompt


def test_grading_returns_one_verdict_per_question(doc, fake_ai):
    client = TestClient(app)
    body = {"pfad": doc, "seite": 7, "fragen": ["Was ist H0?", "Was ist H1?"], "antworten": ["Nullhypothese", ""]}
    data = client.post("/api/reader/bewerten", headers=AUTH, json=body).json()
    assert [r["urteil"] for r in data["bewertung"]] == ["richtig", "offen"]  # unbekanntes Urteil wird „offen“
    assert (data["richtig"], data["gesamt"]) == (1, 2)
    assert "(leer)" in fake_ai[0]["prompt"]


def test_wrong_number_of_verdicts_is_an_error(doc, monkeypatch):
    monkeypatch.setattr(ai, "complete", lambda *a, **k: {"bewertung": []})
    body = {"pfad": doc, "seite": 3, "fragen": ["A?"], "antworten": ["a"]}
    answer = TestClient(app).post("/api/reader/bewerten", headers=AUTH, json=body)
    assert answer.status_code == 400 and "unvollständig" in answer.json()["detail"]


def test_scanned_document_and_ai_errors_are_explained(doc, fake_ai, monkeypatch):
    client = TestClient(app)
    monkeypatch.setattr(markdown_docs, "ensure", lambda p, r, **kw: ("", "gescannt"))
    answer = client.post("/api/reader/fragen", headers=AUTH, json={"pfad": doc, "seite": 1})
    assert answer.status_code == 400 and "gescannt" in answer.json()["detail"]
    monkeypatch.setattr(markdown_docs, "ensure", lambda p, r, **kw: (PAGES, "text"))
    monkeypatch.setattr(ai, "complete", lambda *a, **k: (_ for _ in ()).throw(ai.AIError("Limit erreicht")))
    answer = client.post("/api/reader/fragen", headers=AUTH, json={"pfad": doc, "seite": 1})
    assert answer.status_code == 400 and answer.json()["detail"] == "Limit erreicht"


def test_reader_checks_token_path_and_input(doc, fake_ai):
    client = TestClient(app)
    assert client.post("/api/reader/fragen", json={"pfad": doc, "seite": 1}).status_code == 403
    assert client.post("/api/reader/bewerten", json={}).status_code == 403
    post = lambda url, body: client.post(url, headers=AUTH, json=body).status_code  # noqa: E731
    assert post("/api/reader/fragen", {"pfad": "../../etc/passwd", "seite": 1}) == 404
    assert post("/api/reader/fragen", {"pfad": doc, "seite": 0}) == 422
    assert post("/api/reader/bewerten", {"pfad": doc, "seite": 1, "fragen": ["A?"], "antworten": []}) == 422
    assert post("/api/reader/bewerten", {"pfad": doc, "seite": 1, "fragen": ["A?"], "antworten": ["a", "b"]}) == 422
    assert not fake_ai


def test_page_count_of_the_document(doc):
    client = TestClient(app)
    url = "/api/reader/seiten"
    assert client.get(url, headers=AUTH, params={"pfad": doc}).json() == {"seiten": None}  # kaputte PDF
    writer = PdfWriter()
    for _ in range(3):
        writer.add_blank_page(100, 100)
    writer.write(core.MIRROR_DIR / doc)
    assert client.get(url, headers=AUTH, params={"pfad": doc}).json() == {"seiten": 3}
    assert client.get(url, params={"pfad": doc}).status_code == 403
    assert client.get(url, headers=AUTH, params={"pfad": "../../etc/passwd"}).status_code == 404


def test_reader_is_off_by_default(doc, fake_ai):
    core.save_config({**core.load_config(), "features": {}})
    assert TestClient(app).post("/api/reader/fragen", headers=AUTH, json={"pfad": doc, "seite": 1}).status_code == 404
