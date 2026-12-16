"""ecoreps als Quelle: Kapitel über die ecoreps-Schnittstelle abrufen und als saubere PDFs ablegen.

Die Kapitel-API liefert den Text nur als gerenderte LaTeX-Bilder (ein Bild je Abschnitt), dazu die
Vimeo-Videos je Abschnitt. Ablauf:
- parse.py:  Antworten der Schnittstelle -> Datenmodell (model.py), ohne Netz testbar
- render.py: Kapitel -> druckfertiges HTML mit eigener Vorlage (Bilder, Videokarten, keine Seitenreste)
- store.py:  Ablage. Technik (Rohantworten, Bilder, Zuordnung) unter <Datenordner>/ecoreps/,
             PDFs und Videos sichtbar im Spiegel unter <Kurs>/ecoreps/ (der Abgleich kopiert sie in den
             Zielordner, wie eigene Uploads)
Abruf (Login, Schnittstelle) und PDF-Erzeugung folgen in einem eigenen Schritt (Issue V3).
"""
