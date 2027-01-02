# Lernkontext: was die KI je Aufgabe erfährt

Eine Kontextschicht für alle Nutzer. Ausgewählt wird an genau einer Stelle, `server/lernkontext.py`.

## Aufbau

| Schicht | Inhalt | Herkunft | Ändern |
|---|---|---|---|
| 1 Arbeitsregeln | wie erklärt, gefragt, geübt, geplant und bewertet wird | `RULES` im Code, für alle gleich | Pull Request |
| 2 Kursrahmen | Klausurtermin | `klausuren.json` | Kursseite |
| 3 Lernstand | Ergebnisse je Thema, offene Fehler, Nachfragen, mit Datum | bei jeder Anfrage aus `lernereignisse.json`, `lernstand.json`, `fehler.json` berechnet | Thema unter der Bewertung oder unter „Meine Fehler“ |
| 4 Angaben | Studiengang, hilfreiche Erklärung, Sprache, Vorwissen, Notizen | freiwillig, `projektpaket/lernprofil.md` | Einstellungen › „Was die KI über dich weiß“, `update_learning_profile` |

| Aufgabe | Wo | Schichten |
|---|---|---|
| `erklaeren` | Tab „Fragen“, Kurs-Chat, „Nachfragen“, MCP | 1 bis 4 |
| `fragen` | „Teste mich“ stellt Fragen | 1 bis 4 |
| `ueben` | Claude Desktop | 1 bis 4 |
| `planen` | Claude Desktop | 1 bis 3 |
| `bewerten` | „Teste mich“ bewertet, MCP | nur 1, sonst färbt die Person das Urteil |

Zusammenfassungen und Karten bekommen nichts davon: Ihr Ergebnis liegt je Dateiinhalt im Cache. Probeklausur und
Aufgaben-Import haben eigene Prüfregeln und sind noch nicht angeschlossen.

## Regeln für Änderungen

- Neue KI-Aufrufe zum Lernen holen sich `lernkontext.rules(aufgabe)` und `lernkontext.build(…)`, nie eigene Auszüge.
- Reihenfolge im Prompt: Regeln im Systemtext, Material, Lernkontext, Verlauf, Frage.
- Aktueller Stand statt Summe: Die Einschätzung eines Themas folgt aus den letzten 6 Antworten. Ein Fehler bleibt offen,
  solange er offen auf der Fehlerliste steht; nach 30 Tagen heißt er „länger her, erst prüfen“.
- Ereignisse bleiben stehen, der Stand wird abgeleitet. Keine zweite Kopie speichern, die veralten kann.
- Angaben trägt nur die Person ein (oder eine KI nach ihrem Ja). Nicht erfassen: Lerntyp, Motivation, Gesundheit,
  Vergleiche mit anderen.
- Der Schalter in den Einstellungen nimmt Schicht 3 und 4 heraus.

## Warum so

Vorbild sind veröffentlichte Gedächtnis-Aufbauten: getrennte, feste Regeln und veränderlicher Stand (LangGraph, Letta),
strukturiertes Profil mit Vorrang der aktuellen Nachricht (OpenAI Cookbook), Einzelheiten erst bei Bedarf (Anthropic),
Zeitangaben und Herkunft je Aussage (Zep). Studien zu veralteten Erinnerungen (STALE, StateMem) sprechen für einen
ausdrücklichen aktuellen Stand. Eine Vektordatenbank oder ein Gedächtnis-Framework braucht es nicht: Die Daten liegen
schon strukturiert vor und sind klein.

Nicht belegt: dass die Angaben (Schicht 4) Noten verbessern. Am besten belegt ist, den Lernstand zur Auswahl der
nächsten Aufgabe zu nutzen. Startwerte ohne Studienbeleg: 1.500 Zeichen, 6 Antworten, 30 Tage, 3 ausführliche Themen.
