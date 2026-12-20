# Aufgabenpool V1 · Entwurf für den Reader

Stand H46, H60 und H61. Vorschlag für die nächste Implementierung. Keine Migration und keine neuen MCP-Werkzeuge in diesem Schritt.

## Kleinste Einheit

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
  "gruppe_id": null,
  "typ": "einfachwahl",
  "frage": "Wie viel ist 3 + 4?",
  "optionen": ["6", "7", "8"],
  "punkte": null,
  "quelle": {"art": "original", "pfad": "Demo/Test.pdf", "seiten": [2]},
  "loesung": {
    "richtig": [1],
    "beleg": {"pfad": "Demo/Schluessel.pdf", "seiten": [1]},
    "herkunft": "offiziell",
    "pruefung": "belegt",
    "erklaerung": {"text": "Drei plus vier ergibt sieben.", "herkunft": "ki"}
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

## Themen und Lernverlauf

Themen haben pro Kurs eine stabile ID, einen Namen und optional ein übergeordnetes Thema. Skriptabschnitte und ecoreps-Kapitel sind getrennte Quellen für Zuordnungen. Mehrere Abschnitte können auf dasselbe Thema verweisen und umgekehrt. Bei fehlender Evidenz bleibt die Liste leer. Manuelle Korrekturen haben Vorrang vor späteren KI-Vorschlägen.

Ein Lernereignis referenziert Versuch, Aufgaben-ID, Revision, Zeitpunkt, damalige Themen-IDs und Urteil. Fehlerart optional mit Herkunft und Korrektur. Ein erneuter Abruf derselben Bewertung erzeugt kein zweites Ereignis. Eine Wiederholung erhält eine neue Versuchs-ID. Historische und aktuelle Zuordnung getrennt auswerten. Offene Urteile zählen nicht als falsch. MCP liefert je Thema die Anzahl bewerteter Versuche und verschiedener Aufgaben.

## Drei Abnahmefälle mit synthetischen Daten

| Fall | Eingabe | Erwartung |
| --- | --- | --- |
| Analysis | Zwei Kapitel entsprechen einem Skriptabschnitt, eine Wahlaufgabe mit separatem Schlüssel | Beide Kapitel bleiben referenzierbar. Der Lösungsschlüssel bleibt bis zur Auswertung verborgen. |
| Finanzmathematik | Rechnung mit drei Teilaufgaben auf zwei Seiten und nur einer Gesamtpunktzahl | Drei Antworten, ein Kontext, keine erfundenen Teilpunkte. |
| Management | Gemeinsamer Fall mit Matrix und zwei offenen Fragen ohne offiziellen Schlüssel | Kontext bleibt beim Wiederholen sichtbar. Beide Antworten bleiben ohne Bewertung offen. |

## Umsetzung in kleinen Schritten

1. Lesende Adapter für past_exams.Question, exam_layout.Task und Kandidaten aus numbered_tasks. Kandidaten erst nach Prüfung ins Archiv aufnehmen. Bestehende MCP-Formate unverändert lassen. Vorhandene strikte Modelle akzeptieren keine zusätzlichen Felder.
2. IDs und Zuordnungen im Reader unter ctx.data_dir mit core.locked speichern. Umbenennung und wiederholten Import testen. Alte Einträge in fehler.json behalten ihren bisherigen Schlüssel aus Pfad und Frage. Nur eindeutige Treffer verknüpfen.
3. Zuerst eine Klausur vollständig prüfen, danach das Archiv erweitern. Vor dem Massenimport die drei Fälle, fehlende Belege, Korrekturen, doppelte Imports und den Wechsel der Layoutrevision testen.
4. Ereignisspur erst mit stabilen IDs ergänzen. MCP-Leseansicht auf dieselbe Auswertung wie die App setzen.
