# StudyHub · Anleitung

StudyHub lädt die Dateien deiner ILIAS-Kurse der Uni Mannheim auf deinen Mac, sortiert sie in
Kursordner und macht daraus auf Wunsch mit KI Zusammenfassungen und Lernkarten.

## Voraussetzungen

- Mac mit macOS 13 oder neuer, einige hundert MB frei, Internet
- Uni-Kennung (Login wie bei ILIAS)
- Keine Admin-Rechte, kein Xcode, kein git nötig
- Für KI optional: ein eigener API-Key (Claude, ChatGPT oder Gemini) oder Ollama für Gemma auf dem Mac

## Installieren

**Ohne Terminal:** `StudyHub-Installer.dmg` laden (Releases auf github.com/piwi-cell/StudyHub), doppelklicken und im geöffneten Fenster
„StudyHub installieren“ doppelklicken. Nach der Bestätigung dauert es einige Minuten, dann öffnet sich
StudyHub. Der Installer bringt auch Claude Code mit (für Claude über dein Claude-Abo), falls es noch nicht
auf dem Mac ist; anmelden bei Claude kannst du dich danach in StudyHub unter Einstellungen › KI. Klappt
die Installation von Claude Code nicht, meldet der Installer das am Ende – StudyHub läuft trotzdem. Beim ersten Öffnen blockiert macOS die Installer-App, weil sie nicht von Apple notarisiert ist:
Unter macOS 15 und neuer die Meldung schließen, dann Systemeinstellungen › Datenschutz & Sicherheit › bei
„StudyHub installieren“ auf „Trotzdem öffnen“ klicken; unter macOS 13 und 14 Rechtsklick auf die App ›
„Öffnen“. Bricht die Installation ab, nennt die App den Grund; das Protokoll liegt unter
`~/Library/Logs/StudyHub-Installation.log`.

**Mit Terminal:** Terminal öffnen (Programme › Dienstprogramme › Terminal), diesen Befehl einfügen und Return drücken:

```bash
curl -fsSL https://raw.githubusercontent.com/piwi-cell/StudyHub/main/scripts/install.sh | bash
```

Das dauert einige Minuten. Danach liegt die App unter `~/Applications/StudyHub.app` (im Finder:
Benutzerordner › Programme) und öffnet sich. Die Einrichtung führt durch Uni-Login, Kurswahl, Zielordner und
KI.

Ohne diesen Befehl geht es auch so: auf github.com/piwi-cell/StudyHub unter „Code“ › „Download ZIP“ laden,
entpacken, im Terminal `cd ` eintippen (mit Leerzeichen), den Ordner ins Fenster ziehen, Return, dann
`bash scripts/install.sh`.

Tipp: App ins Dock ziehen. Öffnest du sie ein zweites Mal, holt sie das offene Fenster nach vorn.

## Aktualisieren

App beenden (⌘Q) und „StudyHub installieren“ aus der DMG erneut öffnen oder den Installationsbefehl
von oben erneut ausführen.
Einstellungen, Dateien, Lernstand und Zugangsdaten bleiben erhalten. Die installierte Version steht unter
Einstellungen › Über die App.

### Umstieg von ILIAS-Lerner

Bis Version 1.0 hieß die App ILIAS-Lerner. Den Installationsbefehl einfach ausführen: Er installiert
StudyHub, entfernt die alte ILIAS-Lerner.app samt Programmordner und öffnet StudyHub. Einstellungen,
Dateien, Lernstand und Zugangsdaten bleiben. Danach:

- StudyHub.app ins Dock ziehen (das alte Symbol verschwindet).
- Fragt macOS nach dem Schlüsselbund: „Immer erlauben“ (das Programm liegt jetzt an einer anderen Stelle).
- Anki: Neue Karten landen im Stapel „StudyHub::<Kurs>“ statt „ILIAS-Lerner::<Kurs>“.

## Entfernen

```bash
bash "$HOME/Library/Application Support/StudyHub/app/scripts/uninstall.sh"
```

Das entfernt App, Programm und Hintergrund-Jobs. Mit `--alles` am Ende (nach Rückfrage) auch Einstellungen,
geladene Dateien, KI-Ergebnisse, Lernstand und die Einträge im Schlüsselbund. Dein Zielordner mit den
Kursdateien bleibt immer erhalten.

## Was StudyHub kann

StudyHub zeigt links deine Module (ein Modul = ein ILIAS-Kurs) und rechts das gewählte Modul mit seinen Tabs.
Die Startseite sammelt unter **Heute dran**, was ansteht: neue Dateien und fällige Karteikarten.

### Dateien aus ILIAS
- **Synchronisieren** (oben rechts) holt neue und geänderte Dateien aus ILIAS und kopiert sie in deinen Zielordner.
  Automatisch geht das unter Einstellungen › Abgleich › „Automatisch im Hintergrund“ (6–22:30 Uhr).
- Unter **Kurse** (links unten) wählst du, welche Kurse abgeglichen werden, und benennst sie um. Lernstand und
  KI-Ergebnisse bleiben beim Umbenennen erhalten. „Neue Kurse automatisch übernehmen“ hilft zu Semesterbeginn.
- Geänderte Dateien landen als zusätzliche Kopie „… (aktualisiert TT.MM.)“ im Zielordner. Deine Notizen in der
  alten Fassung bleiben so erhalten. Im Zielordner überschreibt oder löscht StudyHub nie etwas.

### Tab „Dokumente“ (Lernplan)
- Jede Datei hat einen Haken (erledigt) und einen Chip, der beim Antippen wechselt: offen → in Arbeit → erledigt
  → nochmal üben. Ein Klick auf den Namen öffnet die Datei in der Vorschau.
- **Eigene Dateien** (oben rechts im Tab Dokumente, oder Dateien ins Fenster ziehen): Sie landen im Kurs unter „Eigene Dateien“.
- Das durchgestrichene Auge blendet eine Datei nur in StudyHub aus (z. B. Organisatorisches). Auf dem Mac bleibt sie, und unter
  „Ausgeblendet“ holst du sie zurück.
- **Klausurtermin eintragen** im Modulkopf: Die Startseite zählt dann die Tage bis zur Klausur.

### Tab „Zusammenfassung“ (mit KI)
- Ein Klick auf ein Dokument unter „Noch ohne Zusammenfassung“ erstellt ein **Lernthema**: Kernidee, Formeln
  bzw. wichtige Begriffe und die typische Klausurfalle, mit Seitenangabe.
- **Einfacher erklären**, **Vorlesen**, **Karten erstellen** und **Abfragen lassen** stehen direkt beim Thema.
- **Frage zu diesem Dokument**: Die KI antwortet nur aus diesem Dokument, die Antworten bleiben gespeichert.
- **Weitergeben**: Zusammenfassung oder Karten an Telegram, Zusammenfassung oder das PDF ans reMarkable.
  **Im Finder zeigen** öffnet den Ordner der Datei.
- **Eigene Zusammenfassung**: selbst schreiben oder hochladen. Daraus lassen sich ebenfalls Karten erstellen.

### Tab „Karteikarten“
- Karten entstehen aus einem Lernthema („Karten erstellen“). Gelernt wird mit **Nochmal**, **Schwer** und
  **Gewusst**; StudyHub plant die Wiederholung danach (wie Anki). Tastatur: Leertaste dreht um, 1/2/3 bewertet.
- Karten aus **Anki** übernehmen oder dorthin schicken („Mit Anki verbinden“, braucht das Add-on AnkiConnect)
  oder als Textdatei importieren und „Für Anki exportieren“.

### Lernseiten (eigene Tabs)
Jede Lernseite ist ein eigener Tab im Kurs: Formelsammlung, Glossar, Übungsaufgaben, Mindmap, Klausur-Checkliste oder
was dir sonst hilft. Über **+** beschreibst du in einem Satz, was du brauchst; Claude liest alle Unterlagen des Kurses
und baut die Seite. Mit Claude Desktop (MCP) sagst du einfach „Leg mir in StudyHub für Statistik ein Glossar an“.
Aufgaben markierst du mit **Konnte ich** oder **Nochmal**; offene erscheinen unter „Heute dran“. Seiten lassen sich
umbenennen und löschen (Baustein „Lernseiten“ unter Einstellungen › Bausteine).

### Suche
Das Suchfeld oben (⌘K) findet Dateinamen und Textstellen in allen Unterlagen, mit Seitenzahl. Den Text bereitet
StudyHub im Hintergrund vor (beim ersten Start einige Minuten); gescannte Folien findet die Suche nur über den Namen.

### Bibliotheken
Die Seite **Bibliotheken** zeigt, wie voll die Bereiche der UB Mannheim gerade sind, und den typischen Verlauf je
Wochentag und Stunde. „Auch messen, wenn die App geschlossen ist“ sammelt dafür im Hintergrund Daten.
Mit Telegram fragst du von unterwegs mit **/bib** (oder z. B. **/bib a3**) und bekommst auf Wunsch eine Nachricht,
wenn ein Bereich voll ist und wenn dort wieder Platz ist. Der Bot antwortet, solange StudyHub auf dem Mac läuft.

### Telegram, reMarkable, GoodNotes
- **Telegram** (Einstellungen › Weitergabe): neue Dateien, Zusammenfassungen, Karten und Bibliotheksmeldungen aufs
  Handy. Dafür legst du bei @BotFather einen eigenen Bot an und fügst seinen Token ein.
- **reMarkable**: per USB (Webinterface am Tablet einschalten) oder über die reMarkable-App für macOS.
- **GoodNotes**: neue PDFs automatisch importieren (Goodnotes für Mac ab macOS 15.7).

## KI mit dem Claude-Abo (ohne API-Key)

Standard ist **Claude (Abo)**: StudyHub nutzt dafür Claude Code im Hintergrund (headless) mit deinem
Claude-Abo (Pro oder Max). Es gibt keine Kosten pro Anfrage, es zählt dein Abo-Kontingent.

1. Claude Code installiert der StudyHub-Installer mit.
2. Einstellungen › KI › Claude (Abo) › **Anmelden**: Im Terminal bestätigen, im Browser mit deinem Claude-Konto
   anmelden, danach in StudyHub **Prüfen**.

Damit laufen Zusammenfassungen, Lernkarten und Lernseiten. Für Lernseiten liest Claude alle Unterlagen des Kurses
(„+“ in der Tableiste, Wunsch eingeben, „Seite erstellen“).

**Markdown-Fassungen:** Jedes Dokument (aus ILIAS und eigene Dateien) legt StudyHub zusätzlich als Markdown ab,
Seiten als „## Seite n“, unter `~/Library/Application Support/ILIAS-Sync/Markdown/<Kurs>/…`. Die KI arbeitet mit
diesen schlanken Textfassungen statt mit den PDFs, das spart viel Kontingent. Auch andere KI-Programme können den
Ordner nutzen (Einstellungen › KI › Markdown für KI-Werkzeuge › Ordner öffnen). Gescannte Folien überträgt Claude
beim ersten Mal selbst in Markdown. Die PDFs bleiben für dich unverändert.

## Datenschutz: was wohin geht

| Was | Wohin |
|---|---|
| Uni-Kennung und Passwort | Schlüsselbund des Macs (Dienst „ILIAS-Sync“); geht nur an den Uni-Login (ILIAS) |
| Kursdateien | Nur auf deinen Mac: Spiegel unter `~/Library/Application Support/ILIAS-Sync`, Kopie in deinem Zielordner |
| API-Keys, Telegram-Token | Schlüsselbund; nie in Dateien oder Protokollen |
| Text aus Kursunterlagen | Nur wenn du eine KI-Funktion nutzt: an den gewählten Anbieter, bei gescannten Folien die PDF selbst |
| Gemma über Ollama | Bleibt komplett auf dem Mac |
| Claude (Abo) | Nur wenn du eine KI-Funktion nutzt: die Markdown-Fassung der Unterlagen an Anthropic, wie bei jedem Claude-Chat |
| Telegram, reMarkable | Nur was du selbst schickst bzw. was der Bot auf deine Befehle antwortet |

Die App öffnet keinen Zugang von außen: Ihr Server hört nur auf dem eigenen Mac (`127.0.0.1`). Was ein
KI-Anbieter mit den Inhalten macht, regeln seine Nutzungsbedingungen. Lade nur Material hoch, das du
weitergeben darfst; Kursunterlagen sind oft nur für Kursteilnehmer bestimmt.

## Kosten

Die App selbst kostet nichts. KI-Anbieter rechnen über deinen API-Key ab, nach verbrauchten Tokens:

- **Gemma über Ollama:** kostenlos, läuft auf dem Mac (langsamer, einfachere Ergebnisse).
- **Gemma über die Gemini API:** mit kostenlosem Key aus Google AI Studio, mit Nutzungsgrenzen.
- **Claude, ChatGPT, Gemini:** kostenpflichtig. Eine Zusammenfassung einer üblichen Foliensammlung kostet
  meist wenige Cent, mit den größten Modellen mehr.

Jedes Ergebnis wird nur einmal pro Dateiinhalt erzeugt und dann wiederverwendet. Einstellungen › KI zeigt eine
Kostenschätzung für den Monat (nach Listenpreisen, ohne Gewähr; die echte Abrechnung steht beim Anbieter). Bei
Gemini gelten Einführungspreise, die sich zum 1.12.2026 bzw. 1.1.2027 verdoppeln. Anfragen über das Claude-Abo kosten nichts extra und sind in der Schätzung nicht enthalten. Setze beim Anbieter ein
Ausgabenlimit, wenn du sicher gehen willst.

## Projektpaket für Claude

Im Kurs unter **Dokumente** erstellt **Projektpaket für Claude** im Kursordner deines Zielordners den Ordner
`Projektpaket`: ein Inhaltsverzeichnis (`INHALT.md`), eine Einweisung für Claude (`STUDYHUB.md`), deinen
Lernstand (`KURS.md`) und jedes Dokument vollständig als Markdown. Jede Datei hat einen festen Anker (z. B.
`VL03`, `Ü04`, steht auch in der Dateiliste), jede Seite und erkannte Aufgabe ebenfalls, etwa `[VL03 · F12]`
oder `[Ü04 · A2b]`. Lade den ganzen Kursordner in ein Claude-Projekt: Claude findet dann jede Folie und zitiert
sie mit diesen Ankern. Neue Dateien aus ILIAS kommen nach dem Abgleich automatisch ins Paket.

## Häufige Fragen

**„StudyHub ist schon geöffnet“ erscheint.**
Die App läuft schon, oft minimiert oder auf einem anderen Schreibtisch. Normalerweise holt ein zweiter
Start das Fenster nach vorn; die Meldung kommt nur, wenn das nicht klappt. Dann im Dock auf das Symbol
klicken oder die App mit ⌘Q beenden und neu öffnen.

**Der Abgleich lädt nichts oder meldet einen Fehler.**
Uni-Login prüfen (Einstellungen), Internet prüfen und „Synchronisieren“ erneut drücken. Während der Abgleich
läuft, zeigt die App den Fortschritt („3 von 8 Kursen fertig“). Details stehen im Protokoll
`~/Library/Logs/ILIAS-Sync.log`.

**Neue Dateien kommen nur, wenn die App offen ist.**
In den Einstellungen „Automatisch im Hintergrund“ einschalten; dann gleicht der Mac regelmäßig ab, auch ohne
geöffnete App.

**macOS fragt nach dem Schlüsselbund-Passwort.**
Das passiert, wenn ein neues Programm zum ersten Mal auf gespeicherte Zugangsdaten zugreift, z. B. nach einem
Update. Mit „Immer erlauben“ bestätigen.

**Gemma antwortet nicht.**
Ollama von ollama.com/download installieren, öffnen und einmal im Terminal `ollama pull gemma3:4b` ausführen.
Alternativ unter Einstellungen › KI einen kostenlosen Key aus Google AI Studio für Gemma hinterlegen.

**Der Telegram-Bot reagiert nicht oder doppelt.**
Ein Bot-Token darf nur von einem Programm gleichzeitig abgefragt werden. Läuft ein anderes Programm mit
demselben Bot (oder eine zweite Installation), nimmt es der App die Nachrichten weg. Jedem Programm einen
eigenen Bot geben.

**Wo liegen meine Dateien?**
Im Zielordner, den du in der Einrichtung gewählt hast (änderbar in den Einstellungen). Programm und Daten der
App liegen unter `~/Library/Application Support/StudyHub` bzw. `…/ILIAS-Sync`, Protokolle unter
`~/Library/Logs`.

## Lizenz

StudyHub: Alle Rechte vorbehalten, Julius Piwaronas (siehe `LICENSE`). Nutzung für das eigene Studium
erlaubt; bitte keine Kopien weitergeben, sondern auf github.com/piwi-cell/StudyHub verweisen.
Drittsoftware: siehe `THIRD_PARTY_NOTICES.md`.
