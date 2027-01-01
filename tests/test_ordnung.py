"""Gliederung nach Art (server/ordnung.py) mit Dateinamen aus echten ILIAS-Kursen."""

import pytest

import ordnung


@pytest.mark.parametrize("path, art, nr", [
    ("VWL/Vorlesungsfolien/Teil 1 (Mikro, Donges)/GVWL Vorlesung 05 (Teil 1) (Update: 28.09.).pdf", "Vorlesung", 5),
    ("VWL/Vorlesungsfolien/Teil 2 (Makro, Habermalz)/GvwlHWS2026Kapitel25WachstumKomplett.pdf", "Vorlesung", 25),
    ("Analysis/Vorlesungsfolien/Lec0Analysis22.pdf", "Vorlesung", 0),
    ("VWL/Uebungen/GVWL Uebungsblatt 06 (Update: 18.10.).pdf", "Übung", 6),
    ("Analysis/Übungen/Ana26Uebung10Loesungen.pdf", "Übung", 10),
    ("VWL/Uebungen/GVWL_HWS26_Uebungungsblatt08.pdf", "Übung", 8),
    ("VWL/Uebungen/GVWL Uebungen - Wochenplan.pdf", "Organisatorisches", None),
    ("Analysis/Klausur Ersttermin/DeckblattAnalysis26T1A.pdf", "Organisatorisches", None),
    ("Analysis/Taschenrechner/TaschenrechnerAnalysis26.pdf", "Organisatorisches", None),
    ("Analysis/Videos zur Vorlesung.url", "Organisatorisches", None),
    ("VWL/Informationen zur Klausur/Loesungsbogen (Muster).pdf", "Organisatorisches", None),
    ("VWL/Wissenswertes/GrowthRates.pdf", "Sonstiges", None),
    ("Accounting/01_Lecture/Quizzes/L01.pdf", "Übung", 1),
    ("SIM/Lectures/MAN_301_02_2026_Microfoundations_21092026.pdf", "Vorlesung", 2),
    ("SIM/Lectures/MAN 301_2026_04_GL PERI_05102026.pdf", "Vorlesung", 4),
    ("SIM/Lectures/MAN 301_2026_Corporate Strategy_handout.pdf", "Vorlesung", None),
    ("SIM/Exercises/MAN_301_2026_Ex_01_Business_Strategy_15092026.pdf", "Übung", 1),
    ("ACC/02_Exercise/ACC300 Exercise Group Allocation_updated 11.Nov.pdf", "Übung", None),
    ("K/Vorlesung/Folien 05.10.2026.pdf", "Vorlesung", None),
    ("K/Vorlesung/Folien (Teil 2).pdf", "Vorlesung", None),
    ("K/Vorlesung/3 - Märkte.pdf", "Vorlesung", 3),
])
def test_ilias_names(path, art, nr):
    info = ordnung.classify(path)
    assert (info["art"], info["nr"]) == (art, nr)


def test_exam_year_term_and_solution():
    info = ordnung.classify("VWL/Alte Klausuren/Klausur_GVWL_2019_T2_Musterloesung.pdf")
    assert (info["art"], info["jahr"], info["termin"], info["loesung"]) == ("Altklausur", 2019, 2, True)
    info = ordnung.classify("Analysis/Klausur Ersttermin/KlausurAnalysis2026T1ALoesungen.pdf")
    assert (info["art"], info["jahr"], info["termin"], info["loesung"]) == ("Altklausur", 2026, 1, True)


def test_own_files_follow_category_import_and_loose():
    assert ordnung.classify("Mathe/Eigene Dateien/Altklausur/2020.pdf")["art"] == "Altklausur"
    assert ordnung.classify("Mathe/Eigene Dateien/Lösung/Blatt 3.pdf")["loesung"] is True
    assert ordnung.classify("Mathe/Eigene Dateien/Takeout/Kapitel 1/01 Titel.pdf")["art"] == "Import"
    assert ordnung.classify("Mathe/Eigene Dateien/Notizen.pdf")["art"] == "Nicht einsortiert"
    assert ordnung.classify("Mathe/Eigene Dateien/Klausur 2021.pdf")["art"] == "Altklausur"  # Name geht vor
    assert ordnung.classify("Mathe/Eigene Zusammenfassungen/Kapitel 1.md")["art"] == "Zusammenfassung"
    assert ordnung.classify("Mathe/ecoreps/01 Grundlagen/1.1 Zahlungsströme.pdf")["art"] == "ecoreps"


def test_sort_exams_newest_first_and_solution_after_sheet():
    names = ["Klausur_2019_T1_A.pdf", "Klausur_2021_T2.pdf", "Klausur_2021_T1_Musterloesung.pdf", "Klausur_2021_T1.pdf"]
    ordered = sorted(names, key=lambda n: ordnung.sort_key(ordnung.classify(f"K/Alte Klausuren/{n}"), n))
    assert ordered == ["Klausur_2021_T1.pdf", "Klausur_2021_T1_Musterloesung.pdf", "Klausur_2021_T2.pdf",
                       "Klausur_2019_T1_A.pdf"]
    sheets = ["Blatt 10.pdf", "Blatt 2 Lösung.pdf", "Blatt 2.pdf"]
    ordered = sorted(sheets, key=lambda n: ordnung.sort_key(ordnung.classify(f"K/Übungen/{n}"), n))
    assert ordered == ["Blatt 2.pdf", "Blatt 2 Lösung.pdf", "Blatt 10.pdf"]


def _ordered(folder: str, names: list[str]) -> list[str]:
    return sorted(names, key=lambda n: ordnung.sort_key(ordnung.classify(f"K/{folder}/{n}"), n))


def test_sort_lectures_with_course_code_and_mixed_separators():
    # Leerzeichen und „_“ im Namen dürfen die Reihenfolge nicht bestimmen (VL04, VL06, …, VL02, VL00 war der Fehler)
    names = ["MAN_301_2026_00_Introduction_07092026.pdf", "MAN_301_2026_01_Business_Strategy_14092026.pdf",
             "MAN_301_02_2026_Microfoundations_21092026.pdf", "MAN 301_2026_04_GL PERI_05102026.pdf",
             "MAN_301_2026_05_Competitive_Strategies_12102026.pdf", "MAN 301_2026_06_GL McKinsey_19102026.pdf",
             "MAN 301_2026_Corporate Strategy_handout.pdf"]
    assert _ordered("Lectures", sorted(names)) == names


def test_sort_numbers_in_names_naturally():
    names = ["Example Solution E1.pdf", "Example Solution E2.pdf", "Example Solution E10.pdf"]
    assert _ordered("Example Solutions", sorted(names)) == names
    names = ["Einführung.pdf", "Einführung_QR-Code.pdf"]
    assert _ordered("Vorlesung", sorted(names, reverse=True)) == names


@pytest.mark.parametrize("folder, names", [
    ("Vorlesung", ["L1 Intro.pdf", "L2 Bilanz.pdf", "L10 Kapital.pdf"]),
    ("Vorlesung", ["Week 1.pdf", "Week_2.pdf", "Week-10.pdf"]),
    ("Vorlesung", ["VL1 Start.pdf", "VL02 Mitte.pdf", "VL 10 Ende.pdf"]),
    ("Übungen", ["Tut1_A.pdf", "Tut2_A.pdf", "Tut10_A.pdf"]),
    ("Übungen", ["Zusätzliche Aufgaben_1.pdf", "Zusätzliche Aufgaben_2.pdf", "Zusätzliche Aufgaben_10.pdf"]),
    ("Example Solutions", ["Example Solution E1.pdf", "Example Solution E2.pdf", "Example Solution E10.pdf"]),
])
def test_sort_common_naming_schemes(folder, names):
    dates = {name: (len(names) - i) * 86400 for i, name in enumerate(names)}  # Datum absichtlich verkehrt
    assert sorted(names, key=lambda n: ordnung.sort_key(
        ordnung.classify(f"K/{folder}/{n}"), n, dates[n])) == names


def test_sort_without_number_by_date_after_numbered():
    files = {"Strategy Execution.pdf": 3, "Corporate Strategy.pdf": 2, "Agile Strategy.pdf": 4, "VL 9.pdf": 5}
    ordered = sorted(files, key=lambda n: ordnung.sort_key(
        ordnung.classify(f"K/Vorlesung/{n}"), n, files[n] * 86400))
    assert ordered == ["VL 9.pdf", "Corporate Strategy.pdf", "Strategy Execution.pdf", "Agile Strategy.pdf"]
