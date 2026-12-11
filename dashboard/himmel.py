"""Astronomische Angaben pro Tag: Sonnenauf-/-untergang, Tageslaenge, Mondphase, sichtbare
Planeten und besondere Ereignisse (Mondphasen, Supermond, Jahreszeitenbeginn, Mondfinsternisse,
Sternschnuppen-Maxima aus sternschnuppen.toml, Zeitumstellung).

Berechnet lokal mit Skyfield und der JPL-Ephemeride DE421 (gueltig 1900-2050). Die Datei
(ca. 17 MB) wird beim ersten Aufruf einmal in den Cache-Ordner geladen."""
from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from sources import TZ

log = logging.getLogger("dashboard")

MONDPHASEN = ["Neumond", "Zunehmender Halbmond", "Vollmond", "Abnehmender Halbmond"]
JAHRESZEITEN = ["Frühlingsanfang", "Sommeranfang · längster Tag",
                "Herbstanfang", "Winteranfang · kürzester Tag"]
FINSTERNIS = {1: "Partielle Mondfinsternis", 2: "Totale Mondfinsternis"}
PLANETEN = [("Merkur", "mercury"), ("Venus", "venus"), ("Mars", "mars"),
            ("Jupiter", "jupiter barycenter"), ("Saturn", "saturn barycenter")]
PLANET_HOEHE = 10.0       # Grad ueber dem Horizont
PLANET_HELLIGKEIT = 1.5   # Groessenklasse (kleiner = heller); mit blossem Auge auch in der Stadt
RICHTUNGEN = ["N", "NO", "O", "SO", "S", "SW", "W", "NW"]
STERNSCHNUPPEN = Path(__file__).parent / "sternschnuppen.toml"


@dataclass
class Ereignis:
    zeit: datetime | None   # None = ganztaegig
    text: str
    zeit_text: str | None = None   # statt der Uhrzeit anzeigen, z. B. "nachts"
    sicht: str = ""                # Bewoelkung laut Vorhersage, z. B. "bedeckt" (render.py)

    @property
    def anzeige(self) -> str:
        return f"{self.text} · {self.sicht}" if self.sicht else self.text


@dataclass
class Himmel:
    datum: date
    aufgang: datetime | None
    untergang: datetime | None
    tageslaenge: timedelta
    aenderung: timedelta          # Tageslaenge gegenueber dem Vortag
    mond_winkel: float            # 0 = Neumond, 90 = zun. Halbmond, 180 = Vollmond, 270 = abn. Halbmond
    mond_licht: float             # beleuchteter Anteil 0..1 (Mittag)
    ereignisse: list[Ereignis] = field(default_factory=list)
    abends: list[tuple[str, str]] = field(default_factory=list)   # (Planet, Richtung)
    morgens: list[tuple[str, str]] = field(default_factory=list)
    spaet: list[tuple[str, str]] = field(default_factory=list)    # um 22 Uhr (Nachtseite)
    sicht_spaet: str = ""         # Bewoelkung dazu (render.py), z. B. "bedeckt"
    sicht_morgens: str = ""
    jahr: list[float] = field(default_factory=list)   # Tageslaenge in Stunden, 365 Tage mitlaufend:
    #                                                   182 Tage vorher, dieser Tag (Mitte), 182 danach

    @property
    def planeten_text(self) -> str:
        teile = []
        for name, liste in (("abends", self.abends), ("morgens", self.morgens)):
            if liste:
                teile.append(f"{name} " + ", ".join(f"{p} ({r})" for p, r in liste))
        return " · ".join(teile)

    @property
    def mond_text(self) -> str:
        p = round(self.mond_licht * 100)
        if p >= 98:
            return f"Vollmond · {p} %"
        if p <= 2:
            return f"Neumond · {p} %"
        return f"{'zunehmend' if self.mond_winkel < 180 else 'abnehmend'} · {p} %"


def _laden(cache: Path):
    from skyfield.api import Loader
    lader = Loader(str(cache / "skyfield"), verbose=False)
    return lader.timescale(), lader("de421.bsp")


def _supermonde(ts, eph, vollmonde) -> set[float]:
    """Vollmonde (tt), die als Supermond gelten. Regel wie timeanddate.com: Abstand Erde-Mond
    im untersten Zehntel zwischen naechstem Perigaeum und vorangehendem Apogaeum."""
    import numpy as np
    if not len(vollmonde):
        return set()
    erde, mond = eph["earth"], eph["moon"]
    jd = np.arange(min(v.tt for v in vollmonde) - 35, max(v.tt for v in vollmonde) + 20, 1 / 24)
    d = erde.at(ts.tt_jd(jd)).observe(mond).distance().km
    innen = np.arange(1, len(d) - 1)
    minima = innen[(d[innen] < d[innen - 1]) & (d[innen] <= d[innen + 1])]
    maxima = innen[(d[innen] > d[innen - 1]) & (d[innen] >= d[innen + 1])]
    ergebnis = set()
    for v in vollmonde:
        p = minima[np.argmin(np.abs(jd[minima] - v.tt))]
        vorher = maxima[maxima < p]
        if not len(vorher):
            continue
        a = vorher[-1]
        abstand = erde.at(v).observe(mond).distance().km
        if abstand <= d[p] + 0.1 * (d[a] - d[p]):
            ergebnis.add(float(v.tt))
    return ergebnis


def _sternschnuppen(datei: Path, von: date, bis: date) -> list[tuple[datetime | None, date, str]]:
    """Maxima aus sternschnuppen.toml (Quelle: IMO Meteor Shower Calendar). Angezeigt wird die
    Nacht, deren Mitte (Mitternacht) dem Maximum am naechsten liegt, am Tag des Abends; die
    Uhrzeit des Maximums liegt oft am Tag und hilft beim Beobachten nicht."""
    if not datei.exists():
        return []
    try:
        daten = tomllib.loads(datei.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        log.error("sternschnuppen.toml: %s", e)
        return []
    ergebnis = []
    for e in daten.get("strom", []):
        m = e["maximum"]
        if isinstance(m, datetime):
            tag = (m.astimezone(TZ) + timedelta(hours=12)).date() - timedelta(days=1)
        else:
            tag = m
        if von <= tag < bis:
            rate = f" · bis {e['zhr']}/h" if e.get("zhr") else ""
            ergebnis.append((None, tag, f"Sternschnuppen: {e['name']}{rate}"))
    return ergebnis


def tageslaengen(lat: float, lon: float, jahr: int, cache: Path) -> list[float]:
    """Tageslaenge (Sonnenauf- bis -untergang) in Stunden fuer jeden Tag eines Jahres;
    zwischengespeichert, weil sie sich nicht aendert."""
    import json
    datei = cache / f"tageslaenge-{jahr}-{lat:.2f}-{lon:.2f}.json"
    try:
        return json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    from skyfield import almanac
    from skyfield.api import wgs84
    ts, eph = _laden(cache)
    beobachter = eph["earth"] + wgs84.latlon(lat, lon)
    a = datetime(jahr, 1, 1, tzinfo=TZ)
    b = datetime(jahr + 1, 1, 1, tzinfo=TZ)
    auf_t, auf_ok = almanac.find_risings(beobachter, eph["sun"], ts.from_datetime(a), ts.from_datetime(b))
    unter_t, unter_ok = almanac.find_settings(beobachter, eph["sun"], ts.from_datetime(a), ts.from_datetime(b))
    auf = {x.astimezone(TZ).date(): x.astimezone(TZ) for x, ok in zip(auf_t, auf_ok) if ok}
    unter = {x.astimezone(TZ).date(): x.astimezone(TZ) for x, ok in zip(unter_t, unter_ok) if ok}
    werte, d = [], a.date()
    while d.year == jahr:
        werte.append(round((unter[d] - auf[d]).total_seconds() / 3600, 4) if d in auf and d in unter else 0.0)
        d += timedelta(days=1)
    try:
        datei.write_text(json.dumps(werte), encoding="utf-8")
    except OSError:
        pass
    return werte


def berechnen(lat: float, lon: float, start: date, tage: int, cache: Path) -> dict[date, Himmel]:
    from skyfield import almanac, eclipselib
    from skyfield.api import wgs84

    ts, eph = _laden(cache)
    ort = wgs84.latlon(lat, lon)
    beobachter = eph["earth"] + ort
    sonne, mond = eph["sun"], eph["moon"]

    def t(d: datetime):
        return ts.from_datetime(d)

    def mitternacht(d: date) -> datetime:
        return datetime.combine(d, datetime.min.time(), TZ)

    # Vortag mitrechnen, um die Aenderung der Tageslaenge zu bestimmen
    t0, t1 = t(mitternacht(start - timedelta(days=1))), t(mitternacht(start + timedelta(days=tage)))
    auf_t, auf_ok = almanac.find_risings(beobachter, sonne, t0, t1)
    unter_t, unter_ok = almanac.find_settings(beobachter, sonne, t0, t1)
    auf = {x.astimezone(TZ).date(): x.astimezone(TZ) for x, ok in zip(auf_t, auf_ok) if ok}
    unter = {x.astimezone(TZ).date(): x.astimezone(TZ) for x, ok in zip(unter_t, unter_ok) if ok}

    def laenge(d: date) -> timedelta:
        if d in auf and d in unter:
            return unter[d] - auf[d]
        return timedelta(0)

    ereignisse: dict[date, list[Ereignis]] = {}

    def merke(zeit: datetime | None, d: date, text: str, zeit_text: str | None = None) -> None:
        ereignisse.setdefault(d, []).append(Ereignis(zeit, text, zeit_text))

    zeiten, phasen = almanac.find_discrete(t0, t1, almanac.moon_phases(eph))
    super_ = _supermonde(ts, eph, [x for x, p in zip(zeiten, phasen) if int(p) == 2])
    for x, p in zip(zeiten, phasen):
        z = x.astimezone(TZ)
        text = MONDPHASEN[int(p)]
        if float(x.tt) in super_:
            text = "Supermond (Vollmond in Erdnähe)"
        merke(z, z.date(), text)

    zeiten, jz = almanac.find_discrete(t0, t1, almanac.seasons(eph))
    for x, j in zip(zeiten, jz):
        z = x.astimezone(TZ)
        merke(z, z.date(), JAHRESZEITEN[int(j)])

    zeiten, arten, _ = eclipselib.lunar_eclipses(t0, t1, eph)
    for x, art in zip(zeiten, arten):
        if int(art) not in FINSTERNIS:
            continue  # Halbschattenfinsternis: mit blossem Auge kaum zu sehen
        hoehe, _, _ = beobachter.at(x).observe(mond).apparent().altaz()
        z = x.astimezone(TZ)
        sichtbar = "" if hoehe.degrees > 0 else " (hier nicht sichtbar)"
        merke(z, z.date(), FINSTERNIS[int(art)] + sichtbar)

    for zeit, tag, text in _sternschnuppen(STERNSCHNUPPEN, start - timedelta(days=1),
                                           start + timedelta(days=tage)):
        merke(zeit, tag, text, "nachts")

    def sichtbar(zeitpunkt: datetime) -> list[tuple[str, str]]:
        from skyfield.magnitudelib import planetary_magnitude
        x = t(zeitpunkt)
        sh, _, _ = beobachter.at(x).observe(sonne).apparent().altaz()
        if sh.degrees > -6:
            return []   # noch zu hell
        liste = []
        for name, key in PLANETEN:
            h, az, _ = beobachter.at(x).observe(eph[key]).apparent().altaz()
            if h.degrees < PLANET_HOEHE:
                continue
            if float(planetary_magnitude(eph["earth"].at(x).observe(eph[key]))) > PLANET_HELLIGKEIT:
                continue
            liste.append((name, RICHTUNGEN[int((az.degrees + 22.5) // 45) % 8]))
        return liste

    ergebnis: dict[date, Himmel] = {}
    jahre: dict[int, list[float]] = {}
    for i in range(tage):
        d = start + timedelta(days=i)
        a, b = mitternacht(d), mitternacht(d + timedelta(days=1))
        if a.utcoffset() != b.utcoffset():
            vor = b.utcoffset() > a.utcoffset()
            merke(None, d, f"Zeitumstellung: Uhr 1 Stunde {'vor' if vor else 'zurück'}")
        mittag = t(a.replace(hour=12))
        ergebnis[d] = Himmel(
            datum=d, aufgang=auf.get(d), untergang=unter.get(d),
            tageslaenge=laenge(d), aenderung=laenge(d) - laenge(d - timedelta(days=1)),
            mond_winkel=float(almanac.moon_phase(eph, mittag).degrees),
            mond_licht=float(almanac.fraction_illuminated(eph, "moon", mittag)),
            ereignisse=sorted(ereignisse.get(d, []),
                              key=lambda e: (e.zeit is not None, e.zeit or a)),
        )
        # Planeten: abends 1 h nach Sonnenuntergang (fruehestens 18 Uhr),
        # morgens 1 h vor Sonnenaufgang (nur wenn das nach 6 Uhr ist)
        for j in (d.year - 1, d.year, d.year + 1):
            if j not in jahre:
                jahre[j] = tageslaengen(lat, lon, j, cache)
        reihe = jahre[d.year - 1] + jahre[d.year] + jahre[d.year + 1]
        i = len(jahre[d.year - 1]) + d.timetuple().tm_yday - 1
        ergebnis[d].jahr = reihe[i - 182:i + 183]
        if d in unter:
            ergebnis[d].abends = sichtbar(max(unter[d] + timedelta(hours=1), a.replace(hour=18)))
            ergebnis[d].spaet = sichtbar(max(unter[d] + timedelta(hours=1), a.replace(hour=22)))
        if d in auf and auf[d] - timedelta(hours=1) >= a.replace(hour=6):
            ergebnis[d].morgens = sichtbar(auf[d] - timedelta(hours=1))
    return ergebnis


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO)
    von = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 7
    for d, h in berechnen(51.34, 12.37, von, n, Path(__file__).parent / "cache").items():
        f = lambda x: f"{x:%H:%M}" if x else "–"  # noqa: E731
        print(d, f(h.aufgang), f(h.untergang), h.tageslaenge, f"{h.aenderung.total_seconds():+.0f}s",
              f"Mond {h.mond_winkel:.0f}° {h.mond_text}", h.planeten_text,
              [(f"{e.zeit:%H:%M}" if e.zeit else "ganzt.", e.text) for e in h.ereignisse])
