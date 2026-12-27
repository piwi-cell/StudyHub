# Gemeinsamer Aufgabenpool

Der Tab „Aufgabenpool“ (Baustein Reader) teilt einzelne, selbst oder mit KI erstellte Aufgaben zwischen Personen, die
denselben Kurscode haben. Üben braucht kein Netz; Auswahlaufgaben werden ohne KI ausgewertet, Freitext mit KI.

## Aufbau

- `tools/pool/worker.mjs`: eigener Cloudflare-Dienst mit D1-Datenbank (`schema.sql`), getrennt von Webseite und Update-Dienst.
- `server/features/reader/shared_pool.py`: Zugang, Prüfung vor dem Teilen, Laden, Üben.
- `ui/studyhub/features/aufgabenpool.js`: Tab im Kurs. Er erscheint erst, wenn eine Dienstadresse eingetragen ist.

| Daten | Ort |
| --- | --- |
| Kurscode und zufällige Gerätekennung | Schlüsselbund, Dienst `StudyHubAufgabenpool` je Kurs-ID |
| Geladene Aufgaben, bereits geübte IDs | `reader/aufgaben-geteilt.json` |
| Aufgaben, Meldungen, Hashes von Code und Gerätekennung | D1-Datenbank |

Der Dienst speichert keine Namen, Dateipfade, Antworten oder IP-Adressen. Cloudflare verarbeitet technische
Verbindungsdaten. Die Datenschutzseite der Webseite muss das vor der Freigabe nennen.

## Paketformat

Jede Aufgabe trägt eine Formatnummer. Format 1 enthält `typ`, `frage`, `optionen`, `richtig`, `loesung`, `thema`, `herkunft`.
Fälle mit Unterfragen werden derzeit nicht zum Teilen angeboten. Sie brauchen eine neue Nummer mit dem ganzen Fall als kleinster
Einheit, in `FORMATE` (Dienst) und `FORMATS` (App). Bestehende Aufgaben bleiben gültig, ältere Apps überspringen neue Formate.

## Automatisch teilen

Beim Beitritt steht der Schalter „Neue Aufgaben automatisch teilen“ sichtbar auf „an“ (Entscheidung Michael, 27.12.2026). Solange die App läuft,
teilt der Baustein jede Minute Aufgaben, die seit dem Einschalten dazugekommen sind. Vorhandene, zurückgehaltene und entfernte
Aufgaben (`bekannt` in `aufgaben-geteilt.json`) werden nicht von selbst geteilt. Nach einem Fehler folgt der nächste Versuch nach
15 Minuten. Im Demo-Modus passiert nichts.

## Regeln

- Importierte Altklausuren werden nie angeboten. Jede Aufgabe wird vor dem Teilen mit PDF-, PPTX- und DOCX-Unterlagen des
  Kurses verglichen; ab 70 % Übereinstimmung mit einer Seite bleibt sie lokal. Umformulierungen und Scans ohne Text erkennt das nicht.
- Eine Meldung blendet die Aufgabe für die meldende Person aus, die zweite von einem anderen Gerät für alle.
- Wer den Kurscode kennt, kann lesen, beitragen und melden. Ein Code lässt sich nicht einzeln entziehen; bei Missbrauch
  einen neuen Pool anlegen.
- Grenzen: 40 Aufgaben je Sendung, 400 neue je Pool und Tag, 3000 je Pool, 50 neue Pools pro Tag.

## Einmalig einrichten

Erledigt am 27.12.2026 (`https://studyhub-pool.juliuspiwaronas.workers.dev`). Die Schritte gelten für einen Neuaufbau; Änderungen
am Dienst brauchen nur Schritt 4.

Braucht Node.js und das Cloudflare-Konto der Webseite. Im Ordner `tools/pool`:

1. `npx wrangler login`
2. `npx wrangler d1 create studyhub-pool` und die ausgegebene `database_id` in `wrangler.toml` eintragen (kein Geheimnis).
3. `npx wrangler d1 execute studyhub-pool --remote --file schema.sql`
4. `npx wrangler deploy`
5. Die ausgegebene Adresse als `URL` in `shared_pool.py` eintragen und per Pull Request ausliefern.

## Lokal ausprobieren

`npx wrangler d1 execute studyhub-pool --local --file schema.sql`, dann `npx wrangler dev --local --port 8799` und StudyHub
mit `STUDYHUB_POOL_URL=http://localhost:8799` starten.

Prüfen: `node --test tests/js/*.cjs` und `uv run pytest tests/test_shared_pool.py`.
