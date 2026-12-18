"""Dark Mode der Oberfläche: Farben laufen über CSS-Variablen, die bei prefers-color-scheme: dark umschalten."""

import re
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "ui" / "studyhub" / "css" / "styles.css").read_text(encoding="utf-8")


def _block(start: str) -> str:
    """Inhalt des ersten { … }-Blocks nach `start` (mit Verschachtelung)."""
    i = CSS.index(start)
    i = CSS.index("{", i)
    tiefe = 0
    for j in range(i, len(CSS)):
        tiefe += {"{": 1, "}": -1}.get(CSS[j], 0)
        if tiefe == 0:
            return CSS[i + 1:j]
    raise AssertionError(f"Block nach {start!r} nicht geschlossen")


def _vars(block: str) -> set[str]:
    return set(re.findall(r"(--[\w-]+)\s*:", block))


def test_dark_mode_folgt_dem_system():
    assert "color-scheme: light dark" in _block(":root")
    assert "@media (prefers-color-scheme: dark)" in CSS


def test_manuell_dunkel_hat_dieselben_werte_wie_das_system():
    # Einstellungen › Darstellung „Dunkel“ bei hellem System: Block für [data-theme="dunkel"] ist eine Kopie
    system = _block('@media (prefers-color-scheme: dark)')
    system = system[system.index("{") + 1:system.rindex("}")]
    manuell = _block(':root[data-theme="dunkel"] {\n')
    assert system.strip() == manuell.strip()


def test_index_setzt_das_erscheinungsbild_vor_dem_ersten_zeichnen():
    html = (Path(__file__).resolve().parent.parent / "ui" / "studyhub" / "index.html").read_text(encoding="utf-8")
    kopf = html[:html.index("</head>")]
    assert "erscheinungsbild" in kopf and "dataset.theme" in kopf


def test_dark_mode_ueberschreibt_alle_farbvariablen():
    hell = _vars(_block(":root"))
    dunkel = _vars(_block("@media (prefers-color-scheme: dark)"))
    # Maße, Schrift und Bewegung bleiben gleich; Variablen, die nur auf andere zeigen, auch.
    ohne_farbe = {v for v in hell if re.match(r"--(r-|gr-|font|ease|dauer|glas-blur)", v)}
    abgeleitet = {"--akzent-flaeche-2", "--auf-akzent"}
    fehlt = hell - ohne_farbe - dunkel - abgeleitet
    assert not fehlt, f"Ohne Dark-Mode-Wert: {sorted(fehlt)}"
    assert dunkel <= hell, f"Nur im Dark Mode definiert: {sorted(dunkel - hell)}"


def test_keine_festen_hell_farben_in_den_regeln():
    # Nach den :root-/@media-Blöcken dürfen warme Schatten und weiße Flächen nur über Variablen kommen.
    regeln = CSS[CSS.index("/* Barrierefreiheit: weniger Transparenz"):]
    assert not re.search(r"rgba\(60, 45, 30,", regeln)
    assert not re.search(r"rgba\(255, 255, 255, \.([3-9])", regeln)  # nur noch dezente Glanzkanten
    assert not re.search(r"background:\s*#(?:fff|FFFFFF)\b", regeln, re.I)


def test_alle_verwendeten_variablen_sind_definiert():
    definiert = _vars(CSS)
    benutzt = set(re.findall(r"var\((--[\w-]+)", CSS))
    assert benutzt <= definiert, sorted(benutzt - definiert)
