"""Bausteinvertrag (server/features/): Prüfung der Deklaration, Ein/Aus ohne Neustart, Lebenszyklus."""

import threading

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

import core
import deps
import features
from app import app
from features.contract import ContractError, Feature

AUTH = {"x-app-token": "test-token"}


def _feature(**changes) -> Feature:
    router = APIRouter(dependencies=[deps.api])

    @router.get("/api/probe")
    def probe() -> dict:
        return {"ok": True}

    return Feature(**{"id": "probe", "name": "Probe", "kind": "werkzeug", "description": "Test.", "router": router,
                      **changes})


@pytest.fixture
def registry(monkeypatch):
    """Eigene Registry für den Test; laufende Threads werden danach gestoppt."""
    items: list[Feature] = []
    monkeypatch.setattr(features, "REGISTRY", items)
    yield items
    features.stop_all()


def _client(feature: Feature) -> TestClient:
    test_app = FastAPI()
    features.mount(test_app, [feature])
    return TestClient(test_app)


def test_every_api_route_checks_the_token():
    """Kern und Bausteine: jede /api-Route trägt check_token."""
    routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/")]
    assert routes and all(features._has_token_check(r.dependant) for r in routes)


def test_registered_features_keep_the_contract():
    features.validate(features.REGISTRY)
    for feature in features.REGISTRY:
        assert features.imported_features(feature.id) == set(), feature.id  # keine Querimporte, kein app


def test_import_check_finds_other_features_and_app(tmp_path, monkeypatch):
    package = tmp_path / "probe"
    package.mkdir()
    (package / "__init__.py").write_text("import app\nfrom features.cards import x\nfrom features.contract import "
                                         "Feature\nfrom features.probe import y\nfrom . import z\n", encoding="utf-8")
    monkeypatch.setattr(features, "PACKAGE_DIR", tmp_path)
    assert features.imported_features("probe") == {"app", "features.cards"}


def test_route_without_token_is_rejected_at_start():
    router = APIRouter()

    @router.get("/api/offen")
    def offen() -> dict:
        return {}

    with pytest.raises(ContractError, match="Sitzungs-Token"):
        features.validate([_feature(router=router)])


@pytest.mark.parametrize("change, message", [({"id": "Probe-1"}, "ID"), ({"kind": "sonstiges"}, "Art")])
def test_invalid_declaration_is_rejected(change, message):
    with pytest.raises(ContractError, match=message):
        features.validate([_feature(**change)])


def test_duplicate_ids_and_telegram_commands_are_rejected():
    with pytest.raises(ContractError, match="doppelt"):
        features.validate([_feature(), _feature()])
    one = _feature(id="eins", telegram={"bib": lambda ctx, text: "1"})
    two = _feature(id="zwei", telegram={"bib": lambda ctx, text: "2"})
    with pytest.raises(ContractError, match="/bib"):
        features.validate([one, two])


def test_switch_takes_effect_without_restart(registry):
    feature = _feature()
    registry.append(feature)
    client = _client(feature)
    assert client.get("/api/probe").status_code == 403  # Token zuerst, auch wenn aus
    assert client.get("/api/probe", headers=AUTH).status_code == 404  # ab Werk aus
    features.set_enabled(feature, True)
    assert client.get("/api/probe", headers=AUTH).json() == {"ok": True}
    assert core.load_config()["features"]["probe"] == {"enabled": True}
    features.set_enabled(feature, False)
    assert client.get("/api/probe", headers=AUTH).status_code == 404


def test_missing_capability_keeps_feature_off(registry):
    feature = _feature(requires=("goodnotes",), default_enabled=True)  # Null-Backend hat kein GoodNotes
    registry.append(feature)
    assert features.enabled(feature) and not features.active(feature)
    assert features.active_ids() == []
    assert _client(feature).get("/api/probe", headers=AUTH).status_code == 404


def test_start_runs_in_thread_and_stops_when_switched_off(registry):
    started, stopped = threading.Event(), threading.Event()

    def start(ctx):
        assert ctx.data_dir == core.APP_DIR / "probe" and ctx.data_dir.is_dir()
        started.set()
        ctx.stopping.wait(5)
        stopped.set()

    feature = _feature(start=start)
    registry.append(feature)
    features.start_all()
    assert features.running() == []  # aus: kein Thread
    features.set_enabled(feature, True)
    assert started.wait(2) and features.running() == ["probe"]
    features.set_enabled(feature, False)
    assert stopped.wait(2)


def test_on_disable_runs_when_switched_off(registry):
    calls = []
    feature = _feature(on_disable=lambda ctx: calls.append(ctx.data_dir.name), default_enabled=True)
    registry.append(feature)
    features.set_enabled(feature, True)
    assert calls == []
    features.set_enabled(feature, False)
    assert calls == ["probe"]


def test_crash_in_start_stays_in_the_feature(registry):
    def start(ctx):
        raise RuntimeError("kaputt")

    feature = _feature(start=start, default_enabled=True)
    registry.append(feature)
    features.start_all()
    for thread in threading.enumerate():
        if thread.name == "baustein-probe":
            thread.join(2)
    assert "Probe: Hintergrundarbeit abgebrochen (kaputt)" in core.LOG_FILE.read_text(encoding="utf-8")
    assert features.running() == []


def test_no_start_in_demo_when_not_allowed(registry, monkeypatch):
    calls = []
    feature = _feature(start=calls.append, run_in_demo=False, default_enabled=True,
                       telegram={"probe": lambda ctx, text: "x"})
    registry.append(feature)
    monkeypatch.setattr(deps, "DEMO", True)
    features.start_all()
    assert features.running() == [] and calls == []
    assert features.telegram_commands() == {}


def test_migrate_runs_once_and_records_version(registry):
    calls = []
    feature = _feature(data_version=2, migrate=lambda ctx, old: calls.append(old), default_enabled=True)
    registry.append(feature)
    features.start_all()
    features.start_all()
    assert calls == [0]
    assert core.load_json(core.APP_DIR / "probe" / "feature.json", {}) == {"data_version": 2}


def test_failed_migration_does_not_start_or_record(registry):
    calls = []

    def migrate(ctx, old):
        raise OSError("voll")

    feature = _feature(migrate=migrate, start=calls.append, default_enabled=True)
    registry.append(feature)
    features.start_all()
    assert calls == [] and features.data_version(feature) == 0


def test_telegram_command_answers_only_when_active(registry):
    feature = _feature(telegram={"probe": lambda ctx, text: f"Antwort {text} in {ctx.data_dir.name}"})
    registry.append(feature)
    answer = features.telegram_commands()["probe"]
    assert answer("x") == "Probe ist in StudyHub ausgeschaltet."
    features.set_enabled(feature, True)
    assert answer("x") == "Antwort x in probe"


def test_course_rename_and_overview_reach_features(registry):
    renamed = []
    feature = _feature(on_course_renamed=lambda ctx, old, new: renamed.append((old, new)),
                       overview=lambda ctx, course: {"faellig": 3, "kurs": course.name, "dateien": len(course.files)})
    registry.append(feature)
    import app as app_module
    app_module.rename_app_data("Alt", "Neu")
    assert renamed == [("Alt", "Neu")]  # auch ausgeschaltet: Daten ziehen mit
    assert features.overview("Statistik", [], {}) == {}
    features.set_enabled(feature, True)
    assert features.overview("Statistik", [{"path": "Statistik/a.pdf"}], {}) == {
        "probe": {"faellig": 3, "kurs": "Statistik", "dateien": 1}}


def test_status_lists_active_features(registry):
    feature = _feature()
    registry.append(feature)
    client = TestClient(app)
    assert client.get("/api/status", headers=AUTH).json()["features"] == []
    features.set_enabled(feature, True)
    assert client.get("/api/status", headers=AUTH).json()["features"] == ["probe"]


def test_studyhub_data_lists_active_features(registry):
    feature = _feature()
    registry.append(feature)
    client = TestClient(app)
    assert client.get("/api/studyhub", headers=AUTH).json()["features"] == []
    features.set_enabled(feature, True)
    assert client.get("/api/studyhub", headers=AUTH).json()["features"] == ["probe"]


# --- Katalog, Bestandsübernahme, Startpakete ----------------------------------------


def test_registered_features_are_off_by_default():
    """Lean-Grundversion: kein Baustein ist ab Werk an."""
    assert not any(feature.default_enabled for feature in features.REGISTRY)


def test_new_installation_starts_lean(registry):
    registry.extend([_feature(existed_before=True), _feature(id="neu", router=None)])
    features.adopt_installation()
    assert core.load_config()["features"] == {"probe": {"enabled": False}, "neu": {"enabled": False}}


def test_existing_installation_keeps_former_core_features(registry):
    core.save_config({**core.load_config(), "uni_id": "mmuster",
                      "features": {"probe": {"alarm": {"schwelle": 85}}}})  # Eintrag ohne Schalter
    registry.extend([_feature(existed_before=True), _feature(id="neu", router=None)])
    features.adopt_installation()
    assert core.load_config()["features"] == {"probe": {"alarm": {"schwelle": 85}, "enabled": True},
                                              "neu": {"enabled": False}}
    features.set_enabled(registry[0], False)
    features.adopt_installation()  # einmalig: ein späterer Start schaltet nicht wieder ein
    assert core.load_config()["features"]["probe"]["enabled"] is False


def test_start_all_adopts_before_starting(registry):
    calls = []
    core.save_config({**core.load_config(), "uni_id": "mmuster"})
    registry.append(_feature(existed_before=True, start=calls.append))
    features.start_all()
    for _ in range(100):
        if calls:
            break
        threading.Event().wait(0.01)
    assert calls and features.enabled(registry[0])


@pytest.mark.parametrize(("pack", "expected"), [("dateien", set()), ("lernen", {"probe"}),
                                                 ("alles", {"probe", "ablage"})])
def test_packs_switch_by_kind(registry, pack, expected):
    registry.extend([_feature(), _feature(id="ablage", kind="ziel", router=None)])
    features.apply_pack(pack)
    assert {f.id for f in registry if features.enabled(f)} == expected


def test_pack_only_touches_changed_features(registry):
    calls = []
    registry.append(_feature(on_disable=lambda ctx: calls.append("aus")))
    features.apply_pack("dateien")  # schon aus: kein on_disable
    assert calls == []


def test_catalog_endpoints(registry, capsys):
    registry.append(_feature(requires=("goodnotes",)))  # Null-Backend hat kein GoodNotes
    client = TestClient(app)
    entry = client.get("/api/features", headers=AUTH).json()["features"][0]
    assert entry == {"id": "probe", "name": "Probe", "kind": "werkzeug", "description": "Test.",
                     "enabled": False, "active": False, "missing": ["goodnotes"]}
    answer = client.patch("/api/features/probe", json={"enabled": True}, headers=AUTH).json()
    assert answer["features"][0]["enabled"] is True and answer["features"][0]["active"] is False
    assert client.post("/api/features/pack", json={"pack": "dateien"}, headers=AUTH).json()["features"][0][
        "enabled"] is False
    log = capsys.readouterr().out  # wer geschaltet hat, steht im Protokoll
    assert "Probe: eingeschaltet (Einstellungen › Bausteine)" in log
    assert "Probe: ausgeschaltet (Startpaket „Nur Dateien“)" in log
    assert client.patch("/api/features/fehlt", json={"enabled": True}, headers=AUTH).status_code == 404
    assert client.post("/api/features/pack", json={"pack": "mehr"}, headers=AUTH).status_code == 422
    assert client.get("/api/features").status_code == 403


def test_switch_per_course(registry):
    registry.append(_feature(overview=lambda ctx, course: {"info": course.name}))
    features.set_enabled(registry[0], True)
    core.update_config(lambda c: c["courses"].update({"Statistik I [V] (HWS 2026)": {
        "name": "Statistik", "sync": True, "url": "", "group": False}}))
    client = TestClient(app)
    url, body = "/api/features/probe/kurse", {"kurs": "Statistik", "enabled": False}
    assert client.patch(url, json=body).status_code == 403
    assert client.patch(url, json=body, headers=AUTH).json() == {"aus": ["probe"]}
    assert features.overview("Statistik", [], {}) == {}  # nur dieser Kurs
    assert features.overview("Andere", [], {}) == {"probe": {"info": "Andere"}}
    detail = next(iter(client.get("/api/studyhub", headers=AUTH).json()["details"].values()))
    assert detail["bausteineAus"] == ["probe"] and detail["features"] == {}
    features.course_renamed("Statistik", "Statistik I")  # der Schalter zieht mit
    assert features.off_by_course() == {"Statistik I": ["probe"]}
    features.set_course(registry[0], "Statistik I", True)
    assert features.off_by_course() == {} and features.enabled(registry[0])
    assert client.patch(url, json={**body, "kurs": "Fehlt"}, headers=AUTH).status_code == 404
    assert client.patch("/api/features/fehlt/kurse", json=body, headers=AUTH).status_code == 404
