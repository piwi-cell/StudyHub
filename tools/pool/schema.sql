-- Aufgabenpool (Cloudflare D1). Codes und Gerätekennungen liegen nur als SHA-256 vor.
CREATE TABLE IF NOT EXISTS pools (id TEXT PRIMARY KEY, tag TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS pools_tag ON pools (tag);
CREATE TABLE IF NOT EXISTS aufgaben (
  pool TEXT NOT NULL, id TEXT NOT NULL, geraet TEXT NOT NULL, tag TEXT NOT NULL,
  format INTEGER NOT NULL, inhalt TEXT NOT NULL, meldungen INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (pool, id)
);
CREATE TABLE IF NOT EXISTS meldungen (
  pool TEXT NOT NULL, aufgabe TEXT NOT NULL, geraet TEXT NOT NULL, grund TEXT NOT NULL,
  PRIMARY KEY (pool, geraet, aufgabe)
);
