"""Chat zum Dokument oder Kurs. Nie ein echter Claude-Aufruf: claude_cli.run wird ersetzt."""

import pytest
from fastapi.testclient import TestClient

import claude_cli
import core
import markdown_docs
from app import app
from features.chat import logic as chat

AUTH = {"x-app-token": "test-token"}
DOC = "Statistik/Vorlesung/07 Tests.txt"
DATA = core.APP_DIR / "chat"  # Datenordner des Bausteins


@pytest.fixture(autouse=True)
def switched_on():
    """Bausteine sind ab Werk aus; diese Tests prüfen den eingeschalteten chat."""
    core.save_config({**core.load_config(), "features": {"chat": {"enabled": True}}})


def _doc(relative: str = DOC, text: str = "Die Nullhypothese H0 wird getestet. " * 20):
    path = core.MIRROR_DIR / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path, relative


@pytest.fixture
def fake_cli(monkeypatch):
    calls = []

    def run(prompt, system, model, schema=None, read_dirs=None, max_turns=1):
        calls.append({"prompt": prompt, "system": system, "schema": schema, "read_dirs": read_dirs,
                      "max_turns": max_turns})
        output = {"antwort": f"Antwort {len(calls)} <b>", "quellen": ["07 Tests, S. 1"]}
        return {"output": output, "model": model, "tokens_in": 10, "tokens_out": 5, "cache_read": 0,
                "cache_write": 0, "cost_usd_estimate": 0.01}

    monkeypatch.setattr(claude_cli, "run", run)
    return calls


def test_document_chat_sends_markdown_and_keeps_history(fake_cli):
    _doc()
    _doc("Statistik/Übung/Blatt 1.txt", "Aufgabe: Teste H0 gegen H1. " * 20)
    client = TestClient(app)
    first = client.post("/api/chat", headers=AUTH, json={"kurs": "Statistik", "pfad": DOC, "text": " Was ist H0? "})
    assert first.status_code == 200
    body = first.json()
    assert [p["rolle"] for p in body.pop("beitraege")] == ["nutzer", "claude"]
    assert body == {"antwort": "Antwort 1 <b>", "quellen": ["07 Tests, S. 1"],
                    "kontext": "Statistik · 07 Tests.txt", "modus": "dokument", "hinweis": ""}
    call = fake_cli[0]
    assert call["prompt"].startswith(f'<dokument pfad="{DOC}">') and "## Seite 1" in call["prompt"]
    assert "Blatt 1" not in call["prompt"] and call["prompt"].endswith("Frage: Was ist H0?")
    assert call["schema"] == chat.SCHEMA and call["read_dirs"] is None and "nicht im Material" in call["system"]

    client.post("/api/chat", headers=AUTH, json={"kurs": "Statistik", "pfad": DOC, "text": "Und H1?"})
    assert "<verlauf>\nFrage: Was ist H0?\n\nAntwort: Antwort 1 <b>\n</verlauf>" in fake_cli[1]["prompt"]

    data = client.get("/api/chat", headers=AUTH, params={"kurs": "Statistik", "pfad": DOC}).json()
    assert [p["rolle"] for p in data["verlauf"]] == ["nutzer", "claude", "nutzer", "claude"]
    assert data["verlauf"][1]["quellen"] == ["07 Tests, S. 1"] and data["kontext"] == "Statistik · 07 Tests.txt"
    assert "installiert" in data["anmelden"]  # in Tests gibt es kein Claude Code
    # Kurs und Dokument haben getrennte Verläufe
    assert client.get("/api/chat", headers=AUTH, params={"kurs": "Statistik"}).json()["verlauf"] == []

    assert client.delete("/api/chat", headers=AUTH, params={"kurs": "Statistik", "pfad": DOC}).json() == {"ok": True}
    assert chat.history(DATA, "Statistik", DOC) == []


def test_course_chat_puts_all_course_documents_into_the_prompt(fake_cli):
    _doc()
    _doc("Statistik/Übung/Blatt 1.txt", "Aufgabe: Teste H0 gegen H1. " * 20)
    _doc("Mathe/Skript.txt", "Ableitungen " * 50)
    answer = TestClient(app).post("/api/chat", headers=AUTH, json={"kurs": "Statistik", "text": "Was kommt dran?"})
    assert answer.json()["modus"] == "kurs" and answer.json()["kontext"] == "Statistik"
    prompt = fake_cli[0]["prompt"]
    assert prompt.startswith('<kurs name="Statistik">') and 'pfad="Statistik/Übung/Blatt 1.txt"' in prompt
    assert "Ableitungen" not in prompt and fake_cli[0]["read_dirs"] is None
    assert len(chat.history(DATA, "Statistik")) == 2


def test_large_course_lets_claude_read_the_markdown_folder(fake_cli, monkeypatch):
    _doc()
    _doc("Statistik/Übung/Blatt 1.txt", "Aufgabe: Teste H0 gegen H1. " * 20)
    monkeypatch.setattr(chat, "MAX_CHARS", 500)
    answer = TestClient(app).post("/api/chat", headers=AUTH, json={"kurs": "Statistik", "text": "Was ist H0?"})
    assert answer.json()["modus"] == "kurs-lesen"
    call = fake_cli[0]
    assert call["read_dirs"] == [markdown_docs.MD_DIR / "Statistik"] and call["max_turns"] == chat.READ_TURNS
    assert str(markdown_docs.md_path(DOC)) in call["prompt"] and "Nullhypothese" not in call["prompt"]


def test_large_course_is_trimmed_for_other_providers(monkeypatch):
    _doc()
    _doc("Statistik/Übung/Blatt 1.txt", "Aufgabe: Teste H0 gegen H1. " * 200)
    monkeypatch.setattr(chat, "MAX_CHARS", 3000)
    seen = {}

    def complete(provider, system, prompt, schema=None, model=None):
        seen["prompt"] = prompt
        return {"antwort": "Kurz", "quellen": []}

    monkeypatch.setattr(chat.ai, "complete", complete)
    files = [(p, core.nfc(p.relative_to(core.MIRROR_DIR).as_posix())) for p in core.MIRROR_DIR.rglob("*.txt")]
    result = chat.ask(DATA, "Statistik", "Was ist H0?", files, "openai")
    assert result["modus"] == "kurs-gekuerzt" and "Claude-Abo" in result["hinweis"]
    assert "[… gekürzt]" in seen["prompt"] and result["quellen"] == []


def test_failed_answer_is_not_stored_and_errors_are_explained(monkeypatch):
    _doc()

    def run(*args, **kwargs):
        raise claude_cli.CLIError("Claude ist nicht angemeldet (Einstellungen › KI › Bei Claude anmelden)")

    monkeypatch.setattr(claude_cli, "run", run)
    client = TestClient(app)
    answer = client.post("/api/chat", headers=AUTH, json={"kurs": "Statistik", "pfad": DOC, "text": "Was ist H0?"})
    assert answer.status_code == 400 and "nicht angemeldet" in answer.json()["detail"]
    assert chat.history(DATA, "Statistik", DOC) == []


def test_chat_checks_token_course_and_path(fake_cli):
    _doc()
    _doc("Mathe/Skript.txt", "Ableitungen " * 50)
    client = TestClient(app)
    post = lambda body, **kw: client.post("/api/chat", json=body, **kw).status_code  # noqa: E731
    assert post({"kurs": "Statistik", "text": "Hallo"}) == 403
    assert client.get("/api/chat", params={"kurs": "Statistik"}).status_code == 403
    assert client.delete("/api/chat", params={"kurs": "Statistik"}).status_code == 403
    assert post({"kurs": "Erfunden", "text": "Hallo"}, headers=AUTH) == 404
    assert post({"kurs": "Statistik", "pfad": "../../etc/passwd", "text": "Hallo"}, headers=AUTH) == 404
    assert post({"kurs": "Statistik", "pfad": "Mathe/Skript.txt", "text": "Hallo"}, headers=AUTH) == 404  # anderer Kurs
    assert post({"kurs": "Statistik", "text": ""}, headers=AUTH) == 422
    assert not fake_cli


def test_scanned_document_is_explained(fake_cli, monkeypatch):
    path, relative = _doc("Statistik/Scan.pdf", "")
    monkeypatch.setattr(chat.ai, "extract_pages", lambda p: ["", ""])
    with pytest.raises(chat.ai.AIError, match="gescannt"):
        chat.ask(DATA, "Statistik", "Was steht da?", [], chat.ai.CLAUDE_ABO, path=path, relative=relative)
    assert not fake_cli


def test_history_moves_with_renamed_course_and_is_limited(fake_cli, monkeypatch):
    path, relative = _doc()
    monkeypatch.setattr(chat, "KEEP", 4)
    for number in range(3):
        chat.ask(DATA, "Statistik", f"Frage {number}", [], chat.ai.CLAUDE_ABO, path=path, relative=relative)
    assert [p["text"] for p in chat.history(DATA, "Statistik", DOC)][0] == "Frage 1"  # älteste Beiträge fallen weg
    chat.ask(DATA, "Statistik", "Überblick?", [(path, relative)], chat.ai.CLAUDE_ABO)
    chat.rename_folder(DATA, "Statistik", "Statistik I")
    assert len(chat.history(DATA, "Statistik I")) == 2
    assert len(chat.history(DATA, "Statistik I", "Statistik I/Vorlesung/07 Tests.txt")) == 4
    assert chat.history(DATA, "Statistik") == []


def _snapshot() -> dict[str, tuple[int, int]]:
    return {p.relative_to(core.APP_DIR).as_posix(): (p.stat().st_mtime_ns, p.stat().st_size)
            for p in core.APP_DIR.rglob("*") if p.is_file()}


def test_chat_writes_only_its_own_folder_and_core_services(fake_cli):
    """Schreibgrenze des Bausteins: eigene Daten nur in APP_DIR/chat/. Markdown-Fassungen, Protokoll und
    config.json (einmalige Umstellung der KI-Wahl) schreiben die Kerndienste, die der Chat aufruft."""
    _doc()
    before = _snapshot()
    client = TestClient(app)
    client.post("/api/chat", headers=AUTH, json={"kurs": "Statistik", "pfad": DOC, "text": "Was ist H0?"})
    client.post("/api/chat", headers=AUTH, json={"kurs": "Statistik", "text": "Überblick?"})
    client.delete("/api/chat", headers=AUTH, params={"kurs": "Statistik"})
    after = _snapshot()
    changed = {path for path, stamp in after.items() if before.get(path) != stamp}
    outside = {p for p in changed if not p.startswith("chat/")}
    assert "chat/chat.json" in changed
    core_files = ("config.json", ".config.json.lock")  # Sperrdatei: core.update_config
    assert all(p.startswith(("Markdown/", "Logs/")) or p in core_files for p in outside), outside


def test_legacy_history_moves_into_feature_folder():
    import features

    legacy = core.APP_DIR / "KI" / "chat.json"
    legacy.parent.mkdir(parents=True)
    core.save_json(legacy, {"Statistik": [{"rolle": "nutzer", "text": "alt", "zeit": 1}]})
    feature = features.get("chat")
    features.migrate(feature)
    assert not legacy.exists() and chat.history(DATA, "Statistik")[0]["text"] == "alt"
    assert features.data_version(feature) == 1
    core.save_json(legacy, {"x": []})  # zweiter Lauf: Version ist aktuell, nichts passiert
    features.migrate(feature)
    assert legacy.exists() and chat.history(DATA, "Statistik")[0]["text"] == "alt"


def test_legacy_history_conflict_keeps_both():
    import features
    from features.contract import adopt_legacy

    legacy = core.APP_DIR / "KI" / "chat.json"
    legacy.parent.mkdir(parents=True)
    core.save_json(legacy, {"alt": []})
    ctx = features.context(features.get("chat"))
    core.save_json(ctx.data_dir / "chat.json", {"neu": []})
    adopt_legacy(ctx, legacy, "chat.json")
    assert chat.load(DATA) == {"neu": []} and core.load_json(DATA / "chat.json.alt", {}) == {"alt": []}
    assert not legacy.exists()


def test_switched_off_chat_answers_404():
    import features

    client = TestClient(app)
    features.set_enabled(features.get("chat"), False)
    try:
        response = client.get("/api/chat", headers=AUTH, params={"kurs": "Statistik"})
        assert response.status_code == 404 and "ausgeschaltet" in response.json()["detail"]
    finally:
        features.set_enabled(features.get("chat"), True)


# --- Tab „Fragen“ im Reader: Frage zur aufgeschlagenen Seite -----------------------------------------

PDF = "Statistik/Vorlesung/08 Schätzer.pdf"
PAGES = "# 08\n\n## Seite 1\nEinleitung\n\n## Seite 2\nSchätzer sind Zufallsvariablen\n\n## Seite 3\nBias\n"
FULL = {"antwort": "Der Bias ist die Abweichung.", "quellen": [], "seiten": [3, 2, 77], "zusatz": "Auch „Verzerrung“.",
        "tipp": "Erst Definition, dann Beispiel.", "tipp_schritt": 0, "fachfrage": True, "thema": "Schätzer",
        "auffrischen": True}


@pytest.fixture
def slide(monkeypatch):
    """Seite einer PDF mit Text; `state` steuert Textfassung, Bild und KI-Antwort und merkt sich die Anfragen."""
    _doc(PDF, "%PDF")
    state = {"art": "text", "output": dict(FULL), "calls": [], "image_error": ""}

    def pdf_pages(file, start=1, count=1000):
        if state["image_error"]:
            raise chat.page_context.page_images.PageImageError(state["image_error"])
        return 3, [b"jpg%d" % n for n in range(start, min(3, start + count - 1) + 1)]

    def answer(kind):
        def call(provider, system, prompt, *rest):
            images = [p.read_bytes() for p in rest[0]] if kind == "look" else []
            state["calls"].append({"art": kind, "prompt": prompt, "images": images, "model": rest[-1]})
            return state["output"]
        return call

    monkeypatch.setattr(markdown_docs, "ensure",
                        lambda p, r, **kw: ("", "gescannt") if state["art"] == "gescannt" else (PAGES, "text"))
    monkeypatch.setattr(chat.page_context.page_images, "pdf_pages", pdf_pages)
    monkeypatch.setattr(chat.ai, "look", answer("look"))
    monkeypatch.setattr(chat.ai, "complete", answer("complete"))
    return state


def _ask(text="Was ist Bias?", **more):
    body = {"kurs": "Statistik", "pfad": PDF, "text": text, **more}
    return TestClient(app).post("/api/chat", headers=AUTH, json=body)


def _reader_on():
    core.save_config({**core.load_config(), "features": {"chat": {"enabled": True}, "reader": {"enabled": True}}})


def _questions():
    return core.load_json(core.APP_DIR / "reader" / "lernstand.json", {}).get("Statistik", {}).get("hinweise", [])


def test_page_question_sends_page_image_and_separates_general_knowledge(slide):
    body = _ask(seite=3).json()
    call = slide["calls"][0]
    assert call["images"] == [b"jpg3"] and "Aufgeschlagen ist Seite 3" in call["prompt"] and "Bias" in call["prompt"]
    assert call["model"] == chat.page_context.MODEL and body["modus"] == "seite"
    question, answer = body["beitraege"]
    assert question["seite"] == 3 and question["id"] == answer["id"]
    assert answer["seiten"] == [2, 3]  # Seite 77 gibt es nicht
    assert answer["zusatz"] == "Auch „Verzerrung“." and "Verzerrung" not in answer["text"]
    assert answer["tipp"] and "tipp_quelle" not in answer  # keine hinterlegte Strategie: allgemeiner Tipp
    assert answer["lernfrage"] == ""  # ohne Reader führt niemand den Lernstand


def test_scanned_page_works_with_image_only_and_explains_missing_images(slide):
    slide["art"] = "gescannt"
    assert _ask(seite=3).status_code == 200
    assert slide["calls"][0]["images"] == [b"jpg2", b"jpg3"]  # die Seite davor als Hintergrund
    whole = _ask()
    assert whole.status_code == 400 and "einzelnen Seite" in whole.json()["detail"]
    slide["image_error"] = "PDF nicht lesbar"
    failed = _ask(seite=3)
    assert failed.status_code == 400 and "PDF nicht lesbar" in failed.json()["detail"]
    assert _ask(seite=9).status_code == 400


def test_page_question_falls_back_to_text_and_checks_the_page(slide):
    missing = _ask(seite=9)
    assert missing.status_code == 400 and "hat 3 Seiten" in missing.json()["detail"]
    slide["image_error"] = "Seiten als Bild gibt es nur in der Mac-App"
    body = _ask(seite=2).json()
    assert slide["calls"][-1]["art"] == "complete" and "Formeln" in body["hinweis"]
    path = core.MIRROR_DIR / PDF
    chat.ask(DATA, "Statistik", "Was?", [], "gemma", path=path, relative=PDF, page=2)
    assert slide["calls"][-1]["art"] == "complete"


def test_subject_question_enters_learning_state_as_guess_and_leaves_with_deletion(slide):
    _reader_on()
    first = _ask(seite=3).json()["beitraege"][1]
    assert first["thema"] == "Schätzer"
    entry = _questions()[0]
    assert (entry["thema"], entry["zuordnung"], entry["seite"], entry["pfad"]) == ("Schätzer", "vermutet", 3, PDF)
    slide["output"] = {**FULL, "fachfrage": False}
    _ask("Wann ist die Klausur?", seite=3)
    assert len(_questions()) == 1 and "- Schätzer" in slide["calls"][-1]["prompt"]  # Themenliste geht mit
    client = TestClient(app)
    params = {"kurs": "Statistik", "pfad": PDF, "id": first["id"]}
    assert client.delete("/api/chat", headers=AUTH, params=params).json() == {"ok": True}
    assert _questions() == [] and len(chat.history(DATA, "Statistik", PDF)) == 2
    state = core.load_json(core.APP_DIR / "reader" / "lernstand.json", {})
    assert state["Statistik"]["auffrischen"] == {}  # der Vorschlag hing nur an dieser Frage
    assert client.delete("/api/chat", headers=AUTH, params=params).status_code == 404


def test_clearing_the_history_keeps_the_learning_state(slide):
    _reader_on()
    _ask(seite=3)
    TestClient(app).delete("/api/chat", headers=AUTH, params={"kurs": "Statistik", "pfad": PDF})
    assert chat.history(DATA, "Statistik", PDF) == [] and len(_questions()) == 1


def test_changed_question_replaces_the_old_one_in_place(slide):
    _reader_on()
    ids = [_ask(f"Frage {n}", seite=n).json()["beitraege"][0]["id"] for n in (1, 2, 3)]
    _ask("Frage 2 neu", seite=2, ersetzt=ids[1])
    assert [p["text"] for p in chat.history(DATA, "Statistik", PDF)[::2]] == ["Frage 1", "Frage 2 neu", "Frage 3"]
    prompt = slide["calls"][-1]["prompt"]
    talk = prompt.split("<verlauf>")[1].split("</verlauf>")[0]
    assert "Frage (Seite 1): Frage 1" in talk and "Frage 3" not in talk  # nur das Gespräch davor
    assert sorted(q["frage"] for q in _questions()) == ["Frage 1", "Frage 2 neu", "Frage 3"]


def test_learning_tip_names_its_source_only_when_the_step_exists(slide, monkeypatch):
    step = {"name": "Altklausuren", "beleg": "Dann rechnest du alte Klausuren"}
    strategy = {"quelle": "Lernstrategie.pdf", "phasen": [step]}
    monkeypatch.setattr(chat.lernplan, "experience", lambda course: strategy)
    slide["output"] = {**FULL, "tipp_schritt": 1}
    answer = _ask(seite=3).json()["beitraege"][1]
    assert (answer["tipp_quelle"], answer["tipp_beleg"]) == ("Lernstrategie.pdf", "Dann rechnest du alte Klausuren")
    assert "1. Altklausuren" in slide["calls"][0]["prompt"]
    slide["output"] = {**FULL, "tipp_schritt": 5}  # erfundener Schritt: kein Erfahrungsbericht
    chat.clear(DATA, "Statistik", PDF)  # sonst pausiert der Tipp
    again = _ask(seite=3).json()["beitraege"][1]
    assert again["tipp"] and "tipp_quelle" not in again


def test_old_posts_without_id_can_be_deleted(slide):
    DATA.mkdir(parents=True, exist_ok=True)
    core.save_json(DATA / "chat.json", {PDF: [{"rolle": "nutzer", "text": "alt", "zeit": 5.5},
                                              {"rolle": "claude", "text": "ja", "zeit": 5.5}]})
    ident = chat.history(DATA, "Statistik", PDF)[0]["id"]
    assert chat.remove(DATA, "Statistik", PDF, ident) and chat.load(DATA) == {}


def test_learning_tips_pause_for_two_answers(slide):
    answers = [_ask(seite=3).json()["beitraege"][1] for _ in range(4)]
    assert [bool(a.get("tipp")) for a in answers] == [True, False, False, True]


def test_history_tells_the_reader_that_a_document_is_scanned(slide):
    params = {"kurs": "Statistik", "pfad": PDF}
    client = TestClient(app)
    assert client.get("/api/chat", headers=AUTH, params=params).json()["gescannt"] is False
    slide["art"] = "gescannt"
    assert client.get("/api/chat", headers=AUTH, params=params).json()["gescannt"] is True


def test_recall_suggestion_goes_when_no_remaining_question_asks_for_it(slide):
    _reader_on()
    trigger = _ask("Frage A", seite=3).json()["beitraege"][0]["id"]
    slide["output"] = {**FULL, "auffrischen": False}
    _ask("Frage B", seite=3)
    TestClient(app).delete("/api/chat", headers=AUTH, params={"kurs": "Statistik", "pfad": PDF, "id": trigger})
    state = core.load_json(core.APP_DIR / "reader" / "lernstand.json", {})
    assert [q["frage"] for q in _questions()] == ["Frage B"] and state["Statistik"]["auffrischen"] == {}


# --- Modellwahl, Umfang und Kurzfassung zur Person ---------------------------------------------------


def test_model_choice_applies_to_the_tab_only_and_is_remembered(slide):
    client, params = TestClient(app), {"kurs": "Statistik", "pfad": PDF}
    first = client.get("/api/chat", headers=AUTH, params=params).json()
    assert first["modell"] == "schnell" and [m["id"] for m in first["modelle"]] == ["schnell", "gruendlich"]
    answer = _ask(seite=3, umfang="seite", modell="gruendlich").json()["beitraege"][1]
    assert slide["calls"][-1]["model"] == chat.ai.DEFAULT_CLAUDE_MODEL and answer["modell"] == "Claude Opus 5.5"
    assert client.get("/api/chat", headers=AUTH, params=params).json()["modell"] == "gruendlich"
    assert _ask(seite=3).json()["beitraege"][1]["modell"] == "Claude Sonnet 5.5"  # ohne Wahl wie bisher
    assert _ask(seite=3, modell="erfunden").status_code == 422
    chat.ask(DATA, "Statistik", "Was?", [], "openai", "gpt-x", core.MIRROR_DIR / PDF, PDF, 3, chosen="gruendlich")
    assert slide["calls"][-1]["model"] == "gpt-x"  # andere Anbieter behalten ihr Modell


def test_document_question_keeps_the_open_page_as_image(slide):
    body = _ask(seite=3, umfang="dokument").json()
    call = slide["calls"][-1]
    assert body["modus"] == "dokument" and call["images"] == [b"jpg3"] and "## Seite 1" in call["prompt"]
    assert "Aufgeschlagen ist Seite 3" in call["prompt"]
    assert body["beitraege"][0]["umfang"] == "dokument" and body["beitraege"][1]["seiten"] == [2, 3]
    slide["image_error"] = "PDF nicht lesbar"
    assert "Ohne Bild" in _ask(seite=3, umfang="dokument").json()["hinweis"]
    slide["image_error"] = ""
    assert _ask(seite=9, umfang="dokument").status_code == 400


def test_course_question_from_the_tab_stays_in_the_document_talk(slide, monkeypatch):
    _doc("Statistik/Übung/Blatt 1.txt")
    small = _ask(seite=3, umfang="kurs").json()
    assert small["modus"] == "kurs" and slide["calls"][-1]["images"] == [b"jpg3"]
    assert small["beitraege"][1]["seiten"] == []  # Seitenzahlen wären ohne Datei nicht eindeutig
    assert len(chat.history(DATA, "Statistik", PDF)) == 2 and chat.history(DATA, "Statistik") == []
    seen = {}

    def run(prompt, system, model, schema=None, read_dirs=None, max_turns=1):
        seen.update(prompt=prompt, dirs=read_dirs, image=[p.read_bytes() for p in read_dirs[1].iterdir()])
        return {"output": slide["output"]}

    monkeypatch.setattr(claude_cli, "run", run)
    monkeypatch.setattr(chat, "TAB_COURSE_CHARS", 10)
    assert _ask(seite=3, umfang="kurs").json()["modus"] == "kurs-lesen"
    assert seen["dirs"][0] == markdown_docs.MD_DIR / "Statistik" and seen["image"] == [b"jpg3"]
    assert "Bild 1 = Seite 3" in seen["prompt"] and not seen["dirs"][1].exists()  # Bild nur für die Anfrage


def test_question_knows_what_the_person_can_already_do(slide):
    import ki_kontext
    from features.reader import lernstand

    assert _ask(seite=3).status_code == 200 and "<person>" not in slide["calls"][-1]["prompt"]  # noch nichts bekannt
    _reader_on()
    folder = core.APP_DIR / "reader"
    lernstand.record_results(folder, "Statistik", [{"frage": "?", "urteil": u, "thema": t} for t, u in
                             [("Bias", "falsch"), ("Bias", "falsch"), *[("Median", "richtig")] * 3]])
    lernstand.record_results(folder, "Mathe", [{"frage": "?", "urteil": "richtig", "thema": "Ketten"}] * 3)
    ki_kontext.update_profile("Statistik", "- Mag Beispiele mit Zahlen")
    _ask(seite=3)
    prompt = slide["calls"][-1]["prompt"]
    person = prompt.split("<person>")[1].split("</person>")[0]
    assert "Schwierigkeiten: Bias (0 von 2 richtig)" in person and "sicher: Median (3 von 3 richtig)" in person
    assert "Anderer Kurs, Mathe: sicher: Ketten" in person and "Mag Beispiele mit Zahlen" in person
    assert "Lernzeiten" not in person  # leere Punkte der Vorlage bleiben weg


def test_question_notes_what_may_still_be_unclear(slide):
    _reader_on()
    slide["output"] = {**FULL, "unklar": "Bias und Varianz"}
    _ask(seite=3)
    assert _questions()[0]["schwierigkeit"] == "Bias und Varianz"
    _ask(seite=3)
    assert "dabei unklar: Bias und Varianz" in slide["calls"][-1]["prompt"]


def test_suggested_note_enters_the_profile_only_on_click(slide):
    import ki_kontext

    slide["output"] = {**FULL, "merken": "Kann die\n## Kettenregel schon"}
    answer = _ask(seite=3).json()["beitraege"][1]
    assert answer["merken"] == "Kann die ## Kettenregel schon" and not ki_kontext.profile_file().exists()
    client, body = TestClient(app), {"kurs": "Statistik", "pfad": PDF, "id": answer["id"]}
    for _ in range(2):  # zweiter Klick trägt nicht doppelt ein
        assert client.post("/api/chat/merken", headers=AUTH, json=body).json() == {"ok": True}
    assert ki_kontext.read_profile("Statistik")["inhalt"].count("Kettenregel") == 1
    assert chat.history(DATA, "Statistik", PDF)[1]["gemerkt"] is True
    assert client.post("/api/chat/merken", headers=AUTH, json={**body, "id": "x"}).status_code == 404
    assert client.post("/api/chat/merken", json=body).status_code == 403
