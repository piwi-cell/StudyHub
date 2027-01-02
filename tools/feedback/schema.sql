-- Feedback aus der App (Cloudflare D1). Keine Gerätekennung, keine IP-Adressen.
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER PRIMARY KEY AUTOINCREMENT, zeit TEXT NOT NULL,
  text TEXT NOT NULL, kontakt TEXT NOT NULL, version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS feedback_zeit ON feedback (zeit);
