# Feedback aus der App

Der Knopf „Feedback geben“ (oben rechts und unter Einstellungen › Über die App) schickt Text, freiwilligen Kontakt und
App-Version an einen kleinen eigenen Dienst. Gesendet wird nur auf Klick; im Demo-Modus nie.

- App: `ui/studyhub/js/feedback.js`, `POST /api/feedback`, `core/feedback.py`.
- Dienst: `tools/feedback/worker.mjs` (Cloudflare-Worker mit D1-Datenbank), getrennt von Webseite und Aufgabenpool.
- Gespeichert: Zeit, Text, Kontakt, Version. Keine Gerätekennung, keine IP-Adressen. Cloudflare verarbeitet technische
  Verbindungsdaten; die Datenschutzseite der Webseite muss das nennen.
- Grenzen gegen Spam: 100 Einträge je Tag, 2000 insgesamt (für alle zusammen).

## Lesen

`https://studyhub-feedback.juliuspiwaronas.workers.dev` im Browser öffnen. Benutzername beliebig, Passwort ist das
Secret `PASSWORT` (auf dem Mac des Entwicklers im Schlüsselbund, Eintrag `StudyHubFeedback`). Einträge lassen sich dort löschen. Eine Benachrichtigung bei neuem Feedback gibt es nicht.

## Einmalig einrichten

Erledigt am 02.01.2027. Die Schritte gelten für einen Neuaufbau; Änderungen am Dienst brauchen nur Schritt 4.

Braucht Node.js und das Cloudflare-Konto der Webseite. Im Ordner `tools/feedback`:

1. `npx wrangler login`
2. `npx wrangler d1 create studyhub-feedback` und die ausgegebene `database_id` in `wrangler.toml` eintragen.
3. `npx wrangler d1 execute studyhub-feedback --remote --file schema.sql`
4. `npx wrangler deploy`
5. `npx wrangler secret put PASSWORT` (langes, zufälliges Passwort; nicht ins Repo).

## Lokal ausprobieren

`npx wrangler d1 execute studyhub-feedback --local --file schema.sql`, dann `npx wrangler dev --local --port 8798` und
StudyHub ohne `--demo` mit eigenem `ILIAS_SYNC_HOME` und `STUDYHUB_FEEDBACK_URL=http://localhost:8798` starten.

Prüfen: `uv run pytest tests/test_feedback.py`.
