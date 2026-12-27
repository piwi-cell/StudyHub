# Aufgabenpool V1 · Reader

Stand H46, H60 und H61. Das interne Modell ist Task in task_pool.py. Das Importformat ist PastExam in past_exams.py. Siehe docs/mcp.md.

## Kleinste Einheit

Fälle in Entwürfen (H74) heißen ebenfalls Gruppe, haben aber keine PDF-Seiten. Im Versuch trägt jede Unterfrage
ihre `gruppe` als Objekt, unabhängig von der Herkunft.

Eine einzeln beantwortbare Teilaufgabe bekommt eine dauerhafte ID. Eine Klausur ordnet Aufgaben, eine Gruppe liefert gemeinsamen Kontext (Fall, Tabelle, Formel oder Abbildung). Eine Aufgabe darf mehrere Themen haben. Die Reihenfolge im Dokument bestimmt weder Thema noch Identität.

### Beispiel mit künstlichen Daten

```json
{
  "schema_version": 1,
  "kurs_id": "kurs-demo",
  "klausur_id": "termin-demo",
  "aufgabe_id": "aufgabe-demo",
  "revision": 1,
  "nummer": "2a",
  "gruppe": null,
  "typ": "einfachwahl",
  "frage": "Wie viel ist 3 + 4?",
  "optionen": ["6", "7", "8"],
  "punkte": null,
  "quelle": {"art": "original", "pfad": "Demo/Test.pdf", "seiten": [2]},
  "loesung": {
    "richtig": [1],
    "beleg": {"art": "original", "pfad": "Demo/Schluessel.pdf", "seiten": [1]},
    "herkunft": "offiziell",
    "pruefung": "belegt",
    "erklaerung": "Drei plus vier ergibt sieben.",
    "erklaerung_von": "ki"
  },
  "themen": [{"thema_id": "addition", "von": "ki", "status": "vorschlag"}]
}
```

## Regeln für den Import

- Stabile IDs einmal vergeben und mit dem Datensatz behalten. Kursnamen, Dateipfade, Titel, Kapitelnummern und Fragetext können sich ändern. Alte Archivdaten über Kurs-ID, bestehende Klausur-ID und eindeutige Aufgabennummer zuordnen. Bei neuer Nummerierung oder Konflikten Zuordnung bestätigen lassen. Identische Importe erzeugen keine neue Revision.
- Aufgabe und Lösung getrennt belegen. Physische PDF-Seiten ab 1, geordnet und innerhalb der Datei. Im Kurs über mirror_path prüfen. Eine Gruppe hält gemeinsamen Text und Quellen einmal vor. Punkte auf Gruppenebene nur einmal zählen. Unbekannte Punkte bleiben null. Zeit und Gesamtpunkte bleiben am jeweiligen Klausurlayout.
- Einfachwahl und Mehrfachwahl verwenden eindeutige Optionen und nullbasierte Indizes wie im Reader. Bei Einfachwahl genau ein richtiger Index. Ohne Schlüssel bleibt die Lösung null und das Urteil offen. Bei Freitext oder Rechnung keine Antwortindizes. Musterlösung, Teilpunkte, Einheit und Rundung nur aus belegten Vorgaben übernehmen. Keine automatische Bewertung allein anhand einer Musterlösung.
- Original, bearbeitete Fassung und KI-Entwurf unterscheiden. Bei Bearbeitung das Original referenzieren. Für generierte Aufgaben Entwurf und Layoutrevision mitführen. Ein KI-Vorschlag bleibt ungeprüft, bis eine dokumentierte Prüfung erfolgt. Eine KI-Erklärung erbt nie den offiziellen Status des Schlüssels.
- Änderungen an Frage, Optionen, Schlüssel oder gemeinsamem Kontext erzeugen eine neue Inhaltsrevision. Versuche behalten ihren damaligen Stand. Unbekannte Schema-Hauptversionen mit verständlicher Meldung zurückweisen.

## Ausblick auf Themen und Lernverlauf

Themen haben pro Kurs eine stabile ID, einen Namen und optional ein übergeordnetes Thema. Skriptabschnitte und ecoreps-Kapitel sind getrennte Quellen für Zuordnungen. Mehrere Abschnitte können auf dasselbe Thema verweisen und umgekehrt. Bei fehlender Evidenz bleibt die Liste leer. Manuelle Korrekturen haben Vorrang vor späteren KI-Vorschlägen.

Ein Lernereignis referenziert Versuch, Aufgaben-ID, Revision, Zeitpunkt, damalige Themen-IDs und Urteil. Fehlerart optional mit Herkunft und Korrektur. Ein erneuter Abruf derselben Bewertung erzeugt kein zweites Ereignis. Eine Wiederholung erhält eine neue Versuchs-ID. Historische und aktuelle Zuordnung getrennt auswerten. Offene Urteile zählen nicht als falsch. MCP liefert je Thema die Anzahl bewerteter Versuche und verschiedener Aufgaben.

## Drei Abnahmefälle mit synthetischen Daten

| Fall | Eingabe | Erwartung |
| --- | --- | --- |
| Analysis | Zwei Kapitel entsprechen einem Skriptabschnitt, eine Wahlaufgabe mit separatem Schlüssel | Beide Kapitel bleiben referenzierbar. Der Lösungsschlüssel bleibt bis zur Auswertung verborgen. |
| Finanzmathematik | Rechnung mit drei Teilaufgaben auf zwei Seiten und nur einer Gesamtpunktzahl | Drei Antworten, ein Kontext, keine erfundenen Teilpunkte. |
| Management | Gemeinsamer Fall mit Matrix und zwei offenen Fragen ohne offiziellen Schlüssel | Kontext bleibt beim Wiederholen sichtbar. Beide Antworten bleiben ohne Bewertung offen. |

## Grenzen der ersten Fassung

- Der Reader verknüpft bestehende Originale bei der ersten Nutzung und neue beim Import. Bei Entwürfen werden IDs beim Start aus Kurs-ID, unveränderlicher Entwurfs-ID und Position gebildet. Ungeprüfte Texttreffer bleiben Kandidaten.
- Ein Versuch enthält die zur Startzeit gültigen IDs und Themen. Die Wiederholung übernimmt diesen Stand. Die separate Ereignisspur, ein Themenkatalog und die Verknüpfung früherer Fehler sind noch offen.
- Ein PDF-Beleg ist eine vom Importierenden geprüfte Quellenangabe. Der Server prüft Struktur, Kurs, Seiten und Ausschnitt. Die mathematische Richtigkeit prüft er nicht.
