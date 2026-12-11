"""Erzeugt Hilfsbilder fuer Tests auf dem Kindle (gleiche Schrift/Groesse wie das Dashboard)."""
from pathlib import Path
import sys

from layout import DUNKEL, HELL, MITTEL, Leinwand


def touchtest(ziel: Path, w: int = 758, h: int = 1024) -> None:
    c = Leinwand(w, h)
    M = 36
    c.text(M, 70, "VOLLBILD- UND TOUCHTEST", 20, True, DUNKEL, sperrung=3)
    c.text(M, 140, "Die Kindle-Oberfläche", 44, True)
    c.text(M, 194, "ist jetzt für 60 Sekunden", 44, True)
    c.text(M, 248, "pausiert.", 44, True)
    # Mittellinie und Felder
    c.linie(w / 2, 310, w / 2, h - 220, HELL, 3)
    c.text(w / 4, 560, "LINKS", 40, True, anker="ms")
    c.text(w / 4, 610, "3× tippen", 30, False, DUNKEL, "ms")
    c.text(3 * w / 4, 560, "RECHTS", 40, True, anker="ms")
    c.text(3 * w / 4, 610, "3× tippen", 30, False, DUNKEL, "ms")
    c.text(w / 4, 700, "zuerst", 24, False, MITTEL, "ms")
    c.text(3 * w / 4, 700, "danach", 24, False, MITTEL, "ms")
    c.linie(M, h - 200, w - M, h - 200)
    c.text(M, h - 150, "Danach nichts mehr tun.", 28, True)
    c.text(M, h - 108, "Nach 60 Sekunden kehrt die normale", 26, False, DUNKEL)
    c.text(M, h - 72, "Kindle-Oberfläche von selbst zurück.", 26, False, DUNKEL)
    img = c.fertig()
    tmp = ziel.with_suffix(".tmp.png")
    img.save(tmp, optimize=True)
    tmp.replace(ziel)


def schlaftest(ziel: Path, w: int = 758, h: int = 1024) -> None:
    """Oben 130 px frei lassen: dort schreibt das Testskript Statuszeilen (eips-Text)."""
    c = Leinwand(w, h)
    M = 36
    c.linie(M, 135, w - M, 135)
    c.text(M, 190, "SCHLAFTEST · 3 RUNDEN", 20, True, DUNKEL, sperrung=3)
    c.text(M, 250, "Der Kindle schläft jeweils", 40, True)
    c.text(M, 300, "2 Minuten und wacht dann", 40, True)
    c.text(M, 350, "von selbst auf.", 40, True)
    zeilen = [
        ("Runde 1", "nichts tun"),
        ("Runde 2", "nach ca. 30 Sekunden Schlaf"),
        ("", "Ein/Aus-Taste kurz drücken"),
        ("Runde 3", "nichts tun"),
    ]
    y = 450
    for links, rechts in zeilen:
        if links:
            c.text(M, y, links, 32, True)
        c.text(M + 170, y, rechts, 32, False)
        y += 52
    c.linie(M, y + 10, w - M, y + 10)
    c.text(M, y + 70, "Oben stehen die Ergebnisse jeder Runde.", 26, False, DUNKEL)
    c.text(M, y + 110, "Am Ende startet der Kindle neu (ca. 1 Min.).", 26, False, DUNKEL)
    c.text(M, h - 60, "Gesamtdauer etwa 8 Minuten.", 26, True, MITTEL)
    img = c.fertig()
    tmp = ziel.with_suffix(".tmp.png")
    img.save(tmp, optimize=True)
    tmp.replace(ziel)


if __name__ == "__main__":
    {"touchtest": touchtest, "schlaftest": schlaftest}[sys.argv[1]](Path(sys.argv[2]))
