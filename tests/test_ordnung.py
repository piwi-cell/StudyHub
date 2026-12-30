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
    ("Accounting/01_Lecture/Quizzes/L01.pdf", "Übung", None),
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
