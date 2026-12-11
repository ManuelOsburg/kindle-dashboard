"""Auswertung der Stundenwerte: Tageszusammenfassung, Tageszeiten, Anziehtipps."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable

from sources import STUFE_RANG, Stunde, Warnung

NASS = ("rain", "sleet", "snow", "hail")
# Schwellen (eigene Festlegung, bei Bedarf anpassen)
NASS_MM = 0.1          # ab so viel mm/h zaehlt eine Stunde als nass
BOEEN_WIND = 60        # km/h: trockene Stunde mit solchen Boeen -> "Windig"
WOLKEN_BEDECKT = 85    # % Bewoelkung
WOLKEN_WOLKIG = 55
WOLKEN_HEITER = 20
# Hinweiszeile (eigene Festlegung)
GLAETTE_GRAD = 1       # Niederschlag bei hoechstens so viel Grad -> Glaettegefahr
FROST_STARK = -10      # ab hier "Frost" hervorgehoben
HITZE_GRAD = 30
GEFUEHLT_AB = 2        # "gefuehlt" erst zeigen, wenn es mindestens so viel kaelter wirkt (K)
ABEND_AB = 15          # ab dieser Stunde zeigt die Startseite die naechsten Tageszeiten statt Tage
BOEEN_HINWEIS = 50     # km/h; ab BOEEN_STARK hervorgehoben
BOEEN_STARK = 75
POLLEN_HINWEIS = 4     # Rang 4 = DWD-Stufe 2 "mittel"; ab 5 hervorgehoben
# UV-Index-Stufen nach BfS: 1-2 low, 3-5 moderate, 6-7 high, 8-10 very high, ab 11 extreme
# (bfs.de, UV-Index Einfuehrung); Schutz ab 3 erforderlich -> Hinweis ab 3, ab 6 hervorgehoben
UV_STUFEN = ((11, "extrem"), (8, "sehr hoch"), (6, "hoch"))
NAME = {"rain": "Regen", "sleet": "Schneeregen", "snow": "Schnee", "hail": "Hagel"}

Hell = Callable[[datetime], bool]


def _hell_standard(t: datetime) -> bool:
    return 7 <= t.hour < 17


def symbol_stunde(h: Stunde, nacht: bool) -> str:
    """Wettersymbol fuer eine Stunde aus den Rohwerten (nicht aus dem Bright-Sky-Icon,
    das z. B. leichten Dauerregen als 'cloudy' fuehrt)."""
    tn = "night" if nacht else "day"
    z = h.zustand
    if z == "thunderstorm":
        return "thunderstorm"
    if h.regen >= NASS_MM:
        if z in NASS:
            return z
        return "snow" if h.temp is not None and h.temp <= 0 else "rain"
    if z == "fog":
        return "fog"
    if h.boeen is not None and h.boeen >= BOEEN_WIND:
        return "wind"
    w = h.wolken
    if w is None:  # Rueckfall auf das Bright-Sky-Icon
        i = h.icon or "cloudy"
        return i.replace("-day", "-" + tn).replace("-night", "-" + tn)
    if w >= WOLKEN_BEDECKT:
        return "cloudy"
    if w >= WOLKEN_WOLKIG:
        return f"partly-cloudy-{tn}"
    if w >= WOLKEN_HEITER:
        return f"mostly-clear-{tn}"
    return f"clear-{tn}"


def niederschlagsart(h: Stunde) -> str:
    """Art des Niederschlags einer Stunde fuer die Balken im Verlauf: rain, sleet oder snow
    (Hagel und Gewitter zaehlen als Regen). Wie symbol_stunde: erst die DWD-Angabe, sonst Temperatur."""
    z = h.zustand
    if z in ("snow", "sleet"):
        return z
    if z in ("rain", "hail", "thunderstorm"):
        return "rain"
    return "snow" if h.temp is not None and h.temp <= 0 else "rain"


def zusammenfassen(stunden: list[Stunde], hell: Hell = _hell_standard) -> tuple[str | None, str]:
    """Symbol und Text fuer einen Zeitraum (Tag oder Tageszeit)."""
    if not stunden:
        return None, ""
    nacht = sum(1 for h in stunden if not hell(h.t)) * 2 > len(stunden)
    tn = "night" if nacht else "day"
    sym = [symbol_stunde(h, not hell(h.t)) for h in stunden]
    n = len(sym)
    if "thunderstorm" in sym:
        return "thunderstorm", "Gewitter"
    nasse = [(s, h) for s, h in zip(sym, stunden) if s in NASS]
    if nasse:
        c = Counter(s for s, _ in nasse)
        art = max(("snow", "sleet", "hail", "rain"), key=lambda a: (c[a], a != "rain"))
        summe = sum(h.regen for _, h in nasse)
        if len(nasse) * 2 >= n and summe >= 0.5:
            mittel = summe / len(nasse)
            text = NAME[art]
            if art in ("rain", "snow"):
                if mittel < 0.5:
                    text = "Leichter " + text
                elif mittel >= 2:
                    text = ("Kräftiger " if art == "rain" else "Starker ") + text
            return art, text
        if summe >= 0.3 or len(nasse) >= 2:
            if art == "hail":
                return "hail", "Zeitweise Hagel"
            return f"{art}-showers-{tn}", "Zeitweise " + NAME[art]
    c = Counter(sym)
    if c["fog"] * 3 >= n:
        return "fog", "Nebel"
    if c["wind"] * 3 >= n:
        return "wind", "Windig"
    wolken = [h.wolken for h in stunden if h.wolken is not None]
    if not wolken:
        return c.most_common(1)[0][0], ""
    m = sum(wolken) / len(wolken)
    if m >= WOLKEN_BEDECKT:
        return "cloudy", "Bedeckt"
    if m >= WOLKEN_WOLKIG:
        return f"partly-cloudy-{tn}", "Wolkig"
    if m >= WOLKEN_HEITER:
        return f"mostly-clear-{tn}", "Heiter"
    return f"clear-{tn}", "Klar" if nacht else "Sonnig"

WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
          "September", "Oktober", "November", "Dezember"]


def wochentag_kurz(d: date) -> str:
    return WOCHENTAGE[d.weekday()][:2]


def zahl(x: float, stellen: int = 0) -> str:
    """Deutsche Zahl, z. B. 0,5."""
    s = f"{x:.{stellen}f}"
    if float(s) == 0:
        s = s.lstrip("-")
    return s.replace(".", ",")


def grad(x: float | None) -> str:
    # echtes Minuszeichen (U+2212): breiter als der Bindestrich, aus der Entfernung besser lesbar
    return "–" if x is None else f"{round(x):d}°".replace("-", "−")


@dataclass
class Tageszeit:
    name: str
    von: int
    bis: int  # exklusiv
    icon: str | None = None
    temp: float | None = None
    regen: float = 0.0
    titel: str = ""     # Ueberschrift statt "Name von-bis", z. B. "Heute Abend 17–22"
    zusatz: str = ""    # klein hinter der Temperatur, z. B. "min."


@dataclass
class Tag:
    datum: date
    stunden: list[Stunde]
    tmin: float | None = None
    tmax: float | None = None
    jetzt: float | None = None
    regen: float = 0.0
    regen_wkt: int | None = None
    boeen: float | None = None
    icon: str | None = None
    text: str = ""
    zeiten: list[Tageszeit] = field(default_factory=list)
    gefuehlt: float | None = None   # heute: gefuehlte Temperatur (Windchill) jetzt
    sonne: float | None = None      # Sonnenstunden (heute: die noch kommen)
    rest: bool = False          # Werte gelten fuer den Rest des Tages (heute ab jetzt)
    basis: list[Stunde] = field(default_factory=list)  # ausgewertete Stunden


def _nass_zeit(fenster: list[Stunde], nass: list[Stunde]) -> str:
    """Uhrzeit des Niederschlags im Fenster, z. B. "ab 16 Uhr", "bis 14 Uhr", "9–13 Uhr";
    leer, wenn er das ganze Fenster abdeckt. Bright Sky: der Niederschlag eines Stundenwerts
    gilt fuer die Stunde davor."""
    von, bis = nass[0].t - timedelta(hours=1), nass[-1].t
    f_von, f_bis = fenster[0].t - timedelta(hours=1), fenster[-1].t
    if von <= f_von and bis >= f_bis:
        return ""
    if von <= f_von:
        return f"bis {bis.hour} Uhr"
    if bis >= f_bis:
        return f"ab {von.hour} Uhr"
    return f"{von.hour}–{bis.hour} Uhr"


def tag_auswerten(stunden: list[Stunde], datum: date, jetzt: datetime | None,
                  hell: Hell = _hell_standard) -> Tag:
    hs = [h for h in stunden if h.t.date() == datum]
    tag = Tag(datum, hs)
    basis = hs
    ab = None
    if jetzt is not None and jetzt.date() == datum:
        # heute: nur, was noch kommt (vergangene Nachtstunden interessieren nicht mehr)
        ab = jetzt.replace(minute=0, second=0, microsecond=0)
        rest = [h for h in hs if h.t >= ab]
        if rest:
            basis, tag.rest = rest, True
    tag.basis = basis
    tags = [h for h in basis if 6 <= h.t.hour < 22] or basis
    # Tiefstwert ueber den ganzen Tag (Frost am Morgen), Hoechstwert nur tagsueber
    temps = [h.temp for h in basis if h.temp is not None]
    temps_tag = [h.temp for h in tags if h.temp is not None] or temps
    if temps:
        tag.tmin, tag.tmax = min(temps), max(temps_tag)
    # Niederschlag gilt fuer die Stunde vor dem Zeitstempel: der Tag (0-24 Uhr) umfasst die
    # Zeitstempel 1 Uhr bis 24 Uhr (= 0 Uhr des Folgetags); heute nur, was ab dieser Stunde faellt
    if hs:
        t0 = hs[0].t.replace(hour=0, minute=0, second=0, microsecond=0)
        t1 = t0 + timedelta(days=1)
        regen_h = [h for h in stunden if t0 < h.t <= t1 and not (tag.rest and h.t <= ab)]
    else:
        regen_h = []
    tag.regen = sum(h.regen for h in regen_h)
    sonne = [h.sonne for h in regen_h if h.sonne is not None]   # gilt wie Regen fuer die Stunde davor
    tag.sonne = sum(sonne) / 60 if sonne else None
    wkt = [h.regen_wkt for h in tags if h.regen_wkt is not None]
    tag.regen_wkt = max(wkt) if wkt else None
    boeen = [h.boeen for h in tags if h.boeen is not None]
    tag.boeen = max(boeen) if boeen else None
    # Tagessymbol fuer die helle Tageszeit; ist sie (heute abends) vorbei, gilt die Nacht
    hell_h = [h for h in tags if hell(h.t)]
    if hell_h:
        tag.icon, tag.text = zusammenfassen(hell_h, lambda t: True)
    else:
        tag.icon, tag.text = zusammenfassen(tags or basis, hell)
    # Niederschlag von 6 bis 22 Uhr (im Winter auch nach Sonnenuntergang) mit Uhrzeit
    fenster = [h for h in tags if not (tag.rest and h.t <= ab)]
    nass = [h for h in fenster if symbol_stunde(h, False) in NASS]
    if nass and (sum(h.regen for h in nass) >= 0.3 or len(nass) >= 2):
        zeit = _nass_zeit(fenster, nass)
        if tag.icon in NASS or "showers" in (tag.icon or ""):
            if zeit:
                tag.text = f"{tag.text} {zeit}"
        elif tag.icon != "thunderstorm":
            c = Counter(symbol_stunde(h, False) for h in nass)
            art = max(("snow", "sleet", "hail", "rain"), key=lambda a: (c[a], a != "rain"))
            regen = " ".join(x for x in (zeit, NAME[art]) if x)
            tag.text = f"{tag.text}, {regen}" if tag.text else regen
            # Sonne/Mond nur, wenn der Himmel sonst nicht bedeckt ist
            if art == "hail":
                tag.icon = "hail"
            elif (tag.icon or "").startswith(("partly-cloudy", "mostly-clear", "clear")):
                tag.icon = f"{art}-showers-" + ("night" if tag.icon.endswith("-night") else "day")
            else:
                tag.icon = art
    if jetzt is not None and jetzt.date() == datum:
        aktuell = [h for h in hs if h.t <= jetzt]
        if aktuell and aktuell[-1].temp is not None:
            tag.jetzt = aktuell[-1].temp
            tag.gefuehlt = gefuehlt(aktuell[-1].temp, aktuell[-1].wind)
    for name, von, bis in (("Morgens", 6, 11), ("Mittags", 11, 16), ("Abends", 16, 22)):
        z = Tageszeit(name, von, bis)
        teil = [h for h in hs if von <= h.t.hour < bis]
        if teil:
            z.icon, _ = zusammenfassen(teil, hell)
            t = [h.temp for h in teil if h.temp is not None]
            z.temp = max(t) if name == "Mittags" and t else (sum(t) / len(t) if t else None)
            # Niederschlag gilt fuer die Stunde vor dem Zeitstempel
            z.regen = sum(h.regen for h in hs if von < h.t.hour <= bis)
        tag.zeiten.append(z)
    return tag


def gefuehlt_text(temp: float | None, gef: float | None) -> str:
    """'gefuehlt -3°', wenn es deutlich kaelter wirkt (sonst leer)."""
    if temp is None or gef is None or round(gef) > round(temp) - GEFUEHLT_AB:
        return ""
    return f"gefühlt {grad(gef)}"


def naechste_zeitraeume(stunden: list[Stunde], jetzt: datetime, hell: Hell = _hell_standard,
                        anzahl: int = 3) -> list[Tageszeit]:
    """Die naechsten Tageszeiten ab jetzt (fuer die Startseite am Nachmittag/Abend):
    z. B. Heute Abend, Nachts, Morgen frueh. Nachts zaehlt der Tiefstwert."""
    raster = (("Morgens", "früh", 6, 11), ("Mittags", "Mittag", 11, 16),
              ("Abends", "Abend", 16, 22), ("Nachts", "Nacht", 22, 30))
    tag0 = jetzt.replace(hour=0, minute=0, second=0, microsecond=0)
    ab = jetzt.replace(minute=0, second=0, microsecond=0)
    alle = {h.t: h for h in stunden}
    ergebnis: list[Tageszeit] = []
    for d in range(3):
        for name, wort, von, bis in raster:
            t0 = tag0 + timedelta(days=d, hours=von)
            t1 = tag0 + timedelta(days=d, hours=bis)
            if t1 - ab < timedelta(hours=2):      # (fast) vorbei
                continue
            t0 = max(t0, ab)
            teil = [h for t, h in sorted(alle.items()) if t0 <= t < t1]
            if not teil:
                return ergebnis
            vorn = "Heute" if d == 0 else "Morgen" if d == 1 else WOCHENTAGE[(jetzt.weekday() + d) % 7][:2]
            titel = "Nachts" if name == "Nachts" else f"{vorn} {wort}"
            z = Tageszeit(name, t0.hour, bis % 24, titel=f"{titel} {t0.hour}–{bis % 24}")
            z.icon, _ = zusammenfassen(teil, hell)
            t = [h.temp for h in teil if h.temp is not None]
            if t:
                if name == "Nachts":
                    z.temp, z.zusatz = min(t), "min."
                else:
                    z.temp = max(t) if name == "Mittags" else sum(t) / len(t)
            # Niederschlag gilt fuer die Stunde vor dem Zeitstempel
            z.regen = sum(h.regen for t, h in alle.items() if t0 < t <= t1)
            ergebnis.append(z)
            if len(ergebnis) == anzahl:
                return ergebnis
    return ergebnis


def hinweise(tag: Tag, uv: int | None = None, luft=None,
             pollen: list | None = None) -> list[tuple[str, bool]]:
    """Auffaelliges fuer die Hinweiszeile als (Text, hervorgehoben?); an normalen Tagen leer."""
    h: list[tuple[str, bool]] = []
    if any(x.temp is not None and x.temp <= GLAETTE_GRAD and x.regen >= NASS_MM for x in tag.basis):
        h.append(("Glättegefahr", True))
    if tag.tmax is not None and tag.tmax >= HITZE_GRAD:
        h.append((f"Hitze {grad(tag.tmax)}", True))
    if tag.boeen is not None and tag.boeen >= BOEEN_HINWEIS:
        h.append((f"Böen {round(tag.boeen)} km/h", tag.boeen >= BOEEN_STARK))
    if tag.tmin is not None and tag.tmin <= 0:
        h.append((f"Frost bis {grad(tag.tmin)}", tag.tmin <= FROST_STARK))
    if uv is not None and uv >= 3:
        stufe = next((n for ab, n in UV_STUFEN if uv >= ab), "")
        h.append((f"UV {uv}" + (f" · {stufe}" if stufe else ""), uv >= 6))
    if luft is not None and luft.index >= 2:
        h.append((f"Luft {luft.text}" + (f" ({luft.stoff})" if luft.stoff else ""), luft.index >= 3))
    viel = [(n, r) for n, r, _ in (pollen or []) if r >= POLLEN_HINWEIS]
    if viel:
        h.append(("Pollen: " + ", ".join(n for n, _ in viel[:3]), any(r >= 5 for _, r in viel)))
    h.sort(key=lambda x: not x[1])  # hervorgehobene zuerst, sonst Reihenfolge wie oben
    return h


def gefuehlt(temp: float, wind_kmh: float | None) -> float:
    """Windchill (gilt fuer T <= 10 °C und Wind >= 5 km/h), sonst Lufttemperatur."""
    if wind_kmh is None or temp > 10 or wind_kmh < 5:
        return temp
    v = wind_kmh ** 0.16
    return 13.12 + 0.6215 * temp - 11.37 * v + 0.3965 * temp * v


def anziehen(tag: Tag) -> list[str]:
    """Einfache Regeln fuer die Zeit draussen (7-19 Uhr)."""
    draussen = [h for h in tag.stunden if 7 <= h.t.hour < 19 and h.temp is not None]
    if not draussen:
        return []
    kalt = min(gefuehlt(h.temp, h.wind) for h in draussen)
    warm = max(h.temp for h in draussen)
    regen = sum(h.regen for h in draussen)
    wkt = max((h.regen_wkt or 0) for h in draussen)
    sonnig = sum(1 for h in draussen if h.wolken is not None and h.wolken < WOLKEN_WOLKIG
                 and h.regen < NASS_MM)
    schnee = any(h.zustand in ("snow", "sleet") and h.regen >= NASS_MM for h in draussen)

    teile: list[str] = []
    if kalt < 3:
        teile.append("Winterjacke")
    elif kalt < 10:
        teile.append("Jacke")
    elif warm < 18:
        teile.append("Pullover")
    if kalt <= 5:
        teile.append("Mütze")
    if kalt <= 3:
        teile += ["Schal", "Handschuhe"]
    if schnee or (kalt <= 0 and regen >= 0.5):
        teile.append("Winterstiefel")
    if regen >= 1.0 or wkt >= 50:
        teile.append("Regenschirm" if "Winterjacke" in teile else "Regenjacke")
        if regen >= 5 and "Winterstiefel" not in teile:
            teile.append("Gummistiefel")
    if warm >= 25:
        teile += ["T-Shirt", "kurze Hose"]
    if warm >= 20 and sonnig >= 4:
        teile += ["Sonnencreme", "Kappe"]
    return teile


def warnungen_fuer_tag(warnungen: list[Warnung], datum: date, jetzt: datetime) -> list[Warnung]:
    """Warnungen, die den Tag beruehren und noch nicht abgelaufen sind; schwerste zuerst."""
    from datetime import time, timedelta
    from sources import TZ
    von = datetime.combine(datum, time(0, 0), TZ)
    bis = von + timedelta(days=1)
    treffer = []
    for w in warnungen:
        ende = w.ende or (w.beginn + timedelta(days=1))
        if w.beginn < bis and ende > von and ende > jetzt:
            treffer.append(w)
    treffer.sort(key=lambda w: (-STUFE_RANG.get(w.stufe, 1), w.beginn))
    return treffer
