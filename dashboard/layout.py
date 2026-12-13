"""Zeichnet die Dashboard-Seiten. Gerendert wird in doppelter Aufloesung und dann
verkleinert (glatte Kanten); am Ende auf 16 Graustufen reduziert (E-Ink)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from analysis import (MONATE, WOCHENTAGE, Tag, gefuehlt, gefuehlt_text, grad, niederschlagsart,
                      wochentag_kurz, zahl, zusammenfassen)
from himmel import Himmel
from icons import icon, stern
from sources import Termin, Warnung

S = 2  # Supersampling
SCHRIFT = Path(__file__).parent / "fonts"
SCHWARZ, DUNKEL, MITTEL, HELL, BLASS, WEISS = 0, 68, 119, 170, 221, 255
NACHT = 238   # Hinterlegung der Nachtstunden im Verlauf
MIN_SPANNE = 8  # Temperaturachse im Verlauf: mindestens so viele Grad
STUFE_TEXT = {"minor": "Wetterwarnung", "moderate": "Markantes Wetter",
              "severe": "Unwetterwarnung", "extreme": "Extremes Unwetter"}


class Leinwand:
    def __init__(self, w: int, h: int):
        self.w, self.h = w, h
        self.img = Image.new("L", (w * S, h * S), WEISS)
        self.d = ImageDraw.Draw(self.img)
        self._fonts: dict = {}

    def font(self, groesse: int, fett: bool = False) -> ImageFont.FreeTypeFont:
        key = (groesse, fett)
        if key not in self._fonts:
            datei = "AtkinsonHyperlegible-Bold.ttf" if fett else "AtkinsonHyperlegible-Regular.ttf"
            self._fonts[key] = ImageFont.truetype(str(SCHRIFT / datei), groesse * S)
        return self._fonts[key]

    def breite(self, s: str, groesse: int, fett: bool = False, sperrung: float = 0) -> float:
        return self.font(groesse, fett).getlength(s) / S + sperrung * max(0, len(s) - 1)

    def text(self, x: float, y: float, s: str, groesse: int, fett: bool = False,
             farbe: int = SCHWARZ, anker: str = "ls", sperrung: float = 0) -> float:
        """Schreibt Text; y ist die Grundlinie. Gibt die Breite zurueck."""
        f = self.font(groesse, fett)
        if sperrung:
            b = self.breite(s, groesse, fett, sperrung)
            if anker[0] == "m":
                x -= b / 2
            elif anker[0] == "r":
                x -= b
            for ch in s:
                self.d.text((x * S, y * S), ch, font=f, fill=farbe, anchor="l" + anker[1])
                x += f.getlength(ch) / S + sperrung
            return b
        self.d.text((x * S, y * S), s, font=f, fill=farbe, anchor=anker)
        return f.getlength(s) / S

    def kuerzen(self, s: str, max_b: float, groesse: int, fett: bool = False,
                sperrung: float = 0) -> str:
        if self.breite(s, groesse, fett, sperrung) <= max_b:
            return s
        while s and self.breite(s + "…", groesse, fett, sperrung) > max_b:
            s = s[:-1]
        return s.rstrip() + "…"

    def umbrechen(self, woerter: list[str], max_b: float, groesse: int, fett: bool = False,
                  trenner: str = " · ") -> list[str]:
        zeilen, akt = [], ""
        for w in woerter:
            probe = akt + trenner + w if akt else w
            if akt and self.breite(probe, groesse, fett) > max_b:
                zeilen.append(akt)
                akt = w
            else:
                akt = probe
        if akt:
            zeilen.append(akt)
        return zeilen

    def linie(self, x0, y0, x1, y1, farbe=HELL, breite=2) -> None:
        self.d.line((x0 * S, y0 * S, x1 * S, y1 * S), fill=farbe, width=breite * S)

    def rechteck(self, x0, y0, x1, y1, farbe) -> None:
        self.d.rectangle((x0 * S, y0 * S, x1 * S - 1, y1 * S - 1), fill=farbe)

    def symbol(self, name: str | None, x: float, y: float, groesse: int, farbe: int = SCHWARZ) -> None:
        self.img.paste(farbe, (round(x * S), round(y * S)), icon(name, groesse * S))

    def stern(self, x: float, y: float, groesse: int) -> None:
        self.img.paste(SCHWARZ, (round(x * S), round(y * S)), stern(groesse * S))

    def mond(self, x: float, y: float, groesse: float, winkel: float, dunkel: int = MITTEL) -> None:
        """Mondscheibe mit aktueller Phase (winkel: 0 Neumond, 180 Vollmond); Nordhalbkugel."""
        r = groesse / 2 * S
        cx, cy = x * S + r, y * S + r
        self.d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=dunkel)
        c = math.cos(math.radians(winkel))
        rechts, links = [], []
        for i in range(61):
            dy = -r + 2 * r * i / 60
            hb = math.sqrt(max(0.0, r * r - dy * dy))
            a, b = (hb * c, hb) if winkel < 180 else (-hb, -hb * c)
            links.append((cx + a, cy + dy))
            rechts.append((cx + b, cy + dy))
        self.d.polygon(rechts + links[::-1], fill=WEISS)
        self.d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=SCHWARZ, width=2 * S)

    def fertig(self) -> Image.Image:
        klein = self.img.resize((self.w, self.h), Image.LANCZOS)
        return klein.point(lambda v: round(v / 17) * 17)  # 16 Graustufen


@dataclass
class Seite:
    datum: date
    titel: str                       # "Heute", "Morgen", "Samstag" ...
    tag: Tag
    termine: list[Termin]
    warnungen: list[Warnung]
    anziehen: list[str]
    pollen: list[tuple[str, int, str]]
    ort: str
    stand: datetime
    veraltet: list[str] = field(default_factory=list)  # Namen veralteter Quellen
    zurueck: date | None = None
    weiter: date | None = None
    himmel: Himmel | None = None
    # Wetterverlauf statt Terminen: (Beginn, [(Stunde, Symbol, hell?), ...], [(Sonnenuntergang,
    # Sonnenaufgang), ...]); None = Termine
    verlauf: tuple[datetime, list, list] | None = None
    kalender: str = ""               # Feiertag / Schulferien, z. B. "Weihnachtsferien ab 23.12."
    hinweise: list[tuple[str, bool]] = field(default_factory=list)  # (Text, hervorgehoben?)
    ausblick: list[Tag] = field(default_factory=list)  # naechste Tage (nur Startseite)
    zeitraeume: list = field(default_factory=list)     # naechste Tageszeiten (Startseite abends)


def _dauer(td) -> str:
    m = round(td.total_seconds() / 60)
    return f"{m // 60} h {m % 60:02d} min"


def _zeilen(s: Seite) -> list[tuple[str, str, bool]]:
    """Termine und Himmelsereignisse als (Zeit, Titel, Stern?) in Anzeigereihenfolge."""
    tag_start = datetime.combine(s.datum, datetime.min.time(), s.stand.tzinfo)
    eintraege = []
    for t in s.termine:
        rang = 0 if t.ganztags else 1 if t.beginn < tag_start else 2
        zeit, titel = _termintext(t, s.datum)
        eintraege.append(((rang, t.beginn if rang == 2 else tag_start), zeit, titel, False))
    for e in (s.himmel.ereignisse if s.himmel else []):
        if e.zeit is None:
            eintraege.append(((0, tag_start), e.zeit_text or "ganzt.", e.anzeige, True))
        else:
            eintraege.append(((2, e.zeit), f"{e.zeit:%H:%M}", e.anzeige, True))
    eintraege.sort(key=lambda x: x[0])  # stabil: Termine behalten ihre Reihenfolge
    return [(z, t, st) for _, z, t, st in eintraege]


def _zeile(c: Leinwand, x: float, xt: float, y: float, zeit: str, titel: str, stern_: bool,
           gz: int, gt: int, w: int, M: int) -> None:
    c.text(x, y, zeit, gz if len(zeit) <= 6 else gz - 6, True)
    if stern_:
        c.stern(xt, y - gt * 0.72, round(gt * 0.75))
        xt += gt * 0.95
    c.text(xt, y, c.kuerzen(titel, w - M - xt, gt), gt)


def datumszeile(d: date) -> str:
    return f"{WOCHENTAGE[d.weekday()]}, {d.day}. {MONATE[d.month - 1]}".upper()


def _warnbalken(c: Leinwand, s: Seite, M: int) -> int:
    """Zeichnet den Warnbalken oben und gibt dessen Hoehe zurueck."""
    w = s.warnungen[0]
    schwer = w.stufe in ("moderate", "severe", "extreme")
    hg, vg = (SCHWARZ, WEISS) if schwer else (BLASS, SCHWARZ)
    h = 92
    c.rechteck(0, 0, c.w, h, hg)
    # Warndreieck
    x, y, a = M, 20, 50
    c.d.polygon([(x * S, (y + a) * S), ((x + a / 2) * S, y * S), ((x + a) * S, (y + a) * S)], fill=vg)
    c.text(x + a / 2, y + a - 8, "!", 34, True, hg, "ms")
    tx = M + 68
    c.text(tx, 46, c.kuerzen(w.ereignis or "WARNUNG", c.w - tx - M, 32, True), 32, True, vg)
    zeit = _zeitraum(w, s.datum)
    zusatz = f" · +{len(s.warnungen) - 1} weitere" if len(s.warnungen) > 1 else ""
    c.text(tx, 76, c.kuerzen(f"{STUFE_TEXT.get(w.stufe, 'Warnung')} · {zeit}{zusatz}",
                             c.w - tx - M, 22), 22, False, vg)
    return h


def _zeitraum(w: Warnung, tag: date) -> str:
    def f(t: datetime) -> str:
        return f"{wochentag_kurz(t.date())} {t:%H:%M}"
    if w.ende is None:
        return f"ab {f(w.beginn)} Uhr"
    if w.beginn.date() == w.ende.date():
        return f"{f(w.beginn)}–{w.ende:%H:%M} Uhr"
    return f"{f(w.beginn)} – {f(w.ende)} Uhr"


def _fusszeile(c: Leinwand, s: Seite, M: int) -> None:
    y = c.h - 22
    if s.zurueck:
        c.text(M, y, f"‹ {wochentag_kurz(s.zurueck)} {s.zurueck.day}.", 22, True, DUNKEL)
    if s.weiter:
        c.text(c.w - M, y, f"{wochentag_kurz(s.weiter)} {s.weiter.day}. ›", 22, True, DUNKEL, "rs")
    mitte = f"{s.ort} · Stand {s.stand:%H:%M}"
    if s.veraltet:
        mitte = f"Veraltet: {', '.join(s.veraltet)}"
    c.text(c.w / 2, y, c.kuerzen(mitte, c.w - 2 * M - 220, 18), 18, bool(s.veraltet),
           DUNKEL if s.veraltet else MITTEL, "ms")


def _termintext(t: Termin, tag: date) -> tuple[str, str]:
    if t.ganztags:
        return "ganzt.", t.titel
    if t.beginn.date() < tag:
        return f"bis {t.ende:%H:%M}", t.titel
    return f"{t.beginn:%H:%M}", t.titel


def _himmel_spalte(c: Leinwand, s: Seite, links: float, rechts: float, y: float) -> None:
    """Rechte Spalte neben der grossen Temperatur (hoechstens 240 px breit, nicht links von
    'links'): Sonnenauf-/-untergang, Tageslaenge, deren Verlauf uebers Jahr (Punkt = dieser Tag)."""
    hi = s.himmel
    if not hi or not (hi.aufgang and hi.untergang):
        return
    x0 = max(links, rechts - 240)
    t1 = f"{hi.aufgang:%H:%M} – {hi.untergang:%H:%M}"
    b = c.text(rechts, y + 28, t1, 24, True, SCHWARZ, "rs")
    c.symbol("clear-day", rechts - b - 44, y, 38)
    dm = round(hi.aenderung.total_seconds() / 60)
    zusatz = f" · {'+' if dm > 0 else '−'}{abs(dm)} min" if dm else ""
    c.text(rechts, y + 58, "Tag " + _dauer(hi.tageslaenge) + zusatz, 20, False, DUNKEL, "rs")
    if hi.jahr and rechts - x0 >= 140:
        _jahreskurve(c, x0, y + 76, rechts, y + 120, hi.jahr, s.datum)


def _jahreskurve(c: Leinwand, x0: float, y0: float, x1: float, y1: float,
                 werte: list[float], datum: date) -> None:
    """Kleine Kurve der Tageslaenge ueber ein Jahr, mitlaufend: ein halbes Jahr zurueck (heller)
    und eins voraus, der Tag als Punkt in der Mitte; links kuerzester und laengster Tag als
    Achsenbeschriftung, feine Striche an den Monatsanfaengen."""
    lo, hi_ = min(werte), max(werte)
    n = len(werte)
    heute = n // 2
    erster = datum - timedelta(days=heute)

    def hm(stunden: float) -> str:
        m = round(stunden * 60)
        return f"{m // 60} h {m % 60:02d}"

    oben, unten = hm(hi_), hm(lo)
    lb = max(c.breite(oben, 15), c.breite(unten, 15))
    c.text(x0 + lb, y0 + 5, oben, 15, False, MITTEL, "rs")
    c.text(x0 + lb, y1 + 5, unten, 15, False, MITTEL, "rs")
    x0 += lb + 10

    def P(i: int) -> tuple[float, float]:
        return (x0 + i / (n - 1) * (x1 - x0), y1 - (werte[i] - lo) / (hi_ - lo) * (y1 - y0))

    c.linie(x0, y1 + 3, x1, y1 + 3, HELL, 1)
    for i in range(n):   # Monatsanfaenge
        if (erster + timedelta(days=i)).day == 1:
            x = x0 + i / (n - 1) * (x1 - x0)
            c.linie(x, y1 + 3, x, y1 + 7, HELL, 1)
    c.d.line([(P(i)[0] * S, P(i)[1] * S) for i in range(heute + 1)], fill=HELL, width=2 * S, joint="curve")
    c.d.line([(P(i)[0] * S, P(i)[1] * S) for i in range(heute, n)], fill=DUNKEL, width=2 * S, joint="curve")
    x, yy = P(heute)
    r = 6
    c.d.ellipse(((x - r) * S, (yy - r) * S, (x + r) * S, (yy + r) * S), fill=SCHWARZ, outline=WEISS, width=2 * S)


def _mond_kopf(c: Leinwand, s: Seite, rechts: float, grundlinie: float) -> None:
    """Mondphase rechts in der Kopfzeile."""
    hi = s.himmel
    if not hi:
        return
    b = c.text(rechts, grundlinie, hi.mond_text, 20, False, DUNKEL, "rs")
    c.mond(rechts - b - 38, grundlinie - 24, 30, hi.mond_winkel, DUNKEL)


def _pollen(c: Leinwand, x: float, y: float, pollen: list) -> None:
    """Pollenarten mit Stufe als Punkte (1 = kaum ... 6 = hoch, DWD-Stufen 0-1 ... 3)."""
    c.text(x, y, "POLLEN", 15, True, MITTEL, sperrung=2)
    xx = x + 92
    for name, rang, _ in pollen[:3]:
        xx += c.text(xx, y, name, 20, True, DUNKEL) + 10
        for k in range(6):
            cx, cy, r = xx + k * 13 + 5, y - 7, 4.5
            c.d.ellipse(((cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S),
                        fill=DUNKEL if k < rang else WEISS, outline=DUNKEL, width=S)
        xx += 6 * 13 + 24
    if len(pollen) > 3:
        c.text(xx, y, f"+{len(pollen) - 3}", 18, False, MITTEL)


def _kopf(c: Leinwand, s: Seite, M: int, y: float) -> float:
    """Titel und Datum in einer Zeile, darunter Feiertag/Ferien. Gibt die Unterkante zurueck."""
    w = c.w
    wt = WOCHENTAGE[s.datum.weekday()]
    datum = f"{s.datum.day}. {MONATE[s.datum.month - 1]}"
    if s.titel != wt:
        datum = f"{wt}, {datum}"
    mond_b = c.breite(s.himmel.mond_text, 20) + 46 if s.himmel else 0
    frei = w - 2 * M - mond_b
    tg = 50
    bt = c.breite(s.titel, tg, True)
    dg = 28
    while dg > 18 and bt + 16 + c.breite(datum, dg) > frei:
        dg -= 2
    c.text(M - 2, y + 46, s.titel, tg, True)
    c.text(M + bt + 16, y + 46, c.kuerzen(datum, frei - bt - 16, dg), dg, False, DUNKEL)
    _mond_kopf(c, s, w - M, y + 44)
    if s.kalender:
        # unter der Mondangabe: volle Breite (z. B. Ferien dreier Laender mit Kuerzeln)
        c.text(M, y + 84, c.kuerzen(s.kalender, w - 2 * M, 22, True), 22, True, DUNKEL)
        return y + 104
    return y + 74


def _wetterblock(c: Leinwand, s: Seite, M: int, y: float) -> float:
    """Symbol, grosse Temperatur, Max/Min, Wettertext; gibt die Unterkante zurueck."""
    t = s.tag
    heute = t.jetzt is not None
    gross = t.jetzt if heute else t.tmax
    if gross is None:   # keine Daten (z. B. jenseits des Vorhersagezeitraums)
        _himmel_spalte(c, s, M + 340, c.w - M, y + 8)
        c.text(M, y + 50, "Keine Vorhersage", 36, True, DUNKEL)
        return y + 150
    c.symbol(t.icon, M - 6, y, 150)
    x = M + 172
    c.text(x + 2, y + 16, "JETZT" if heute else "HÖCHSTWERT", 16, True, MITTEL, sperrung=2)
    bt = c.text(x, y + 102, grad(gross), 100, True)
    x2 = x + bt + 20
    b2 = 0.0
    if heute:
        b2 = c.text(x2, y + 60, f"max. {grad(t.tmax)}", 26, False, DUNKEL)
    b2 = max(b2, c.text(x2, y + 98, f"min. {grad(t.tmin)}", 26, False, DUNKEL))
    # rechte Spalte ueber die Hoehe von Symbol und Zahl; der Wettertext steht darunter
    _himmel_spalte(c, s, x2 + b2 + 32, c.w - M, y + 8)
    text, g = t.text or "–", 30
    while g > 22 and c.breite(text, g, True) > c.w - M - x:
        g -= 2
    c.text(x, y + 166, c.kuerzen(text, c.w - M - x, g, True), g, True)
    details = []
    if heute and gefuehlt_text(t.jetzt, t.gefuehlt):
        details.append(gefuehlt_text(t.jetzt, t.gefuehlt))
    if t.regen >= 0.1:
        details.append(("noch " if t.rest else "") + f"{zahl(t.regen, 1 if t.regen < 10 else 0)} mm")
    elif t.stunden:
        details.append("trocken")
    if t.sonne is not None and int(t.sonne + 0.5) >= 1:
        noch = "noch " if t.rest and not any(d.startswith("noch") for d in details) else ""
        details.append(noch + f"{int(t.sonne + 0.5)} h Sonne")
    # Regenrisiko nur, wenn wenig Regen erwartet wird (sonst sagt die Menge mehr)
    if t.regen_wkt is not None and t.regen_wkt >= 20 and t.regen < 1.0:
        details.append(f"Regenrisiko {t.regen_wkt} %")
    # passt nicht alles in die Zeile: hintere Angaben ganz weglassen statt abzuschneiden
    while len(details) > 1 and c.breite(" · ".join(details), 24) > c.w - x - M:
        details.pop()
    c.text(x, y + 198, c.kuerzen(" · ".join(details), c.w - x - M, 24), 24, False, DUNKEL)
    return y + 214


def _hinweise(c: Leinwand, x: float, y: float, liste: list[tuple[str, bool]], max_x: float,
              zeilen_max: int = 2) -> float:
    """Hinweise als Etiketten (hervorgehobene schwarz hinterlegt); gibt die Hoehe zurueck."""
    if not liste:
        return 0
    g, hoehe, pad, abstand = 22, 40, 14, 10
    xx, yy, zeilen = x, y, 1
    for text, stark in liste:
        b = c.breite(text, g, True) + 2 * pad
        if xx + b > max_x and xx > x:
            if zeilen == zeilen_max:
                break
            zeilen += 1
            xx, yy = x, yy + hoehe + abstand
        b = min(b, max_x - xx)
        text = c.kuerzen(text, b - 2 * pad, g, True)
        box = (xx * S, yy * S, (xx + b) * S, (yy + hoehe) * S)
        if stark:
            c.d.rounded_rectangle(box, 8 * S, fill=SCHWARZ)
        else:
            c.d.rounded_rectangle(box, 8 * S, fill=WEISS, outline=SCHWARZ, width=2 * S)
        c.text(xx + pad, yy + 28, text, g, True, WEISS if stark else SCHWARZ)
        xx += b + abstand
    return zeilen * hoehe + (zeilen - 1) * abstand


def _streifen(c: Leinwand, x0: float, y: float, x1: float, felder: list) -> None:
    """3-Spalten-Streifen unten: je (Ueberschrift, Symbol, Wert, Zusatz, Regen in mm)."""
    sb = (x1 - x0) / len(felder)
    for i, (kopf, sym, wert, zusatz, regen) in enumerate(felder):
        x = x0 + i * sb
        if i:
            c.linie(x - 12, y + 8, x - 12, y + 84, BLASS, 1)
        c.text(x, y + 22, kopf, 20, True, DUNKEL)
        if wert is None:
            c.text(x, y + 62, "–", 26, True, MITTEL)
            continue
        c.symbol(sym, x - 4, y + 30, 58)
        tx = x + 64
        b = c.text(tx, y + 62, wert, 28, True)
        if zusatz:
            c.text(tx + b + 4, y + 62, zusatz, 22, False, DUNKEL)
        c.text(tx, y + 88, f"{zahl(regen, 1 if regen < 10 else 0)} mm" if regen >= 0.1 else "trocken",
               18, False, DUNKEL)


def _ausblick(c: Leinwand, x0: float, y: float, x1: float, tage: list[Tag]) -> None:
    """Die naechsten Tage: Wochentag, Symbol, Hoechst-/Tiefstwert, Regen."""
    _streifen(c, x0, y, x1, [(f"{wochentag_kurz(t.datum)} {t.datum.day}.", t.icon,
                              grad(t.tmax) if t.tmax is not None else None,
                              f"/ {grad(t.tmin)}", t.regen) for t in tage])


def _tageszeiten(c: Leinwand, x0: float, y: float, x1: float, t: Tag) -> None:
    """Morgens, mittags, abends: Symbol, Temperatur, Regen."""
    _zeitraeume(c, x0, y, x1, t.zeiten)


def _zeitraeume(c: Leinwand, x0: float, y: float, x1: float, zeiten: list) -> None:
    _streifen(c, x0, y, x1, [(z.titel or f"{z.name} {z.von}–{z.bis}", z.icon,
                              grad(z.temp) if z.temp is not None else None, z.zusatz, z.regen)
                             for z in zeiten])


def _ereignis_zeit(e) -> str:
    return e.zeit_text or (f"{e.zeit:%H:%M}" if e.zeit else "ganzt.")


def tagesseite(s: Seite, w: int, h: int) -> Image.Image:
    c = Leinwand(w, h)
    M = 36
    y = _warnbalken(c, s, M) + 22 if s.warnungen else M - 2
    y = _kopf(c, s, M, y)
    y = _wetterblock(c, s, M, y + 2)
    if s.hinweise:
        y += 4
        y += _hinweise(c, M, y, s.hinweise, w - M) + 20
    t = s.tag

    # Tageszeiten (nur ohne Wetterverlauf; der zeigt den Tagesgang genauer)
    c.linie(M, y, w - M, y)
    if s.verlauf is None:
        sb = (w - 2 * M) / 3
        for i, z in enumerate(t.zeiten):
            x0 = M + i * sb
            c.symbol(z.icon, x0 - 4, y + 18, 70)
            c.text(x0 + 74, y + 36, z.name.upper(), 15, True, MITTEL, sperrung=2)
            c.text(x0 + 74, y + 74, grad(z.temp), 36, True)
            c.text(x0 + 74, y + 100, f"{zahl(z.regen, 1)} mm" if z.regen >= 0.1 else "trocken", 20, False, DUNKEL)
        y += 118
        c.linie(M, y, w - M, y)

    # Himmelsereignisse (ohne Terminliste stehen sie hier)
    if s.verlauf is not None and s.himmel and s.himmel.ereignisse:
        y += 4
        for e in s.himmel.ereignisse[:2]:
            _zeile(c, M, M + 92, y + 26, _ereignis_zeit(e), e.anzeige, True, 20, 22, w, M)
            y += 34
        y += 10
        c.linie(M, y, w - M, y)

    # Unterer Block (von unten nach oben): Fusszeile, Ausblick, Pollen, Anziehen
    unten = h - 50
    if s.zeitraeume or s.ausblick or (s.verlauf is not None and t.zeiten and t.tmax is not None):
        unten -= 100
        if s.zeitraeume:
            _zeitraeume(c, M, unten + 4, w - M, s.zeitraeume)
        elif s.ausblick:
            _ausblick(c, M, unten + 4, w - M, s.ausblick)
        else:
            _tageszeiten(c, M, unten + 4, w - M, t)
        c.linie(M, unten, w - M, unten)
        unten -= 8
    if s.pollen:
        _pollen(c, M, unten - 14, s.pollen)
        unten -= 44
    if s.anziehen:
        zeilen = c.umbrechen(s.anziehen, w - 2 * M, 32, True)[:2]
        yl = unten - 16 - 42 * (len(zeilen) - 1)
        c.text(M, yl - 44, "ANZIEHEN", 18, True, MITTEL, sperrung=3)
        for k, z in enumerate(zeilen):
            c.text(M, yl + 42 * k, z, 32, True)
        oben_block = yl - 44 - 34
    else:
        oben_block = unten
    if s.pollen or s.anziehen:
        c.linie(M, oben_block, w - M, oben_block)
    _fusszeile(c, s, M)

    if s.verlauf is not None:
        start, daten, naechte = s.verlauf
        y += 34
        heute = s.tag.jetzt is not None
        if heute:
            zurueck = int((s.stand.replace(minute=0, second=0, microsecond=0) - start).total_seconds() // 3600)
            kopf = f"LETZTE {zurueck} UND NÄCHSTE {48 - zurueck} STUNDEN" if zurueck > 0 else "NÄCHSTE 48 STUNDEN"
        else:
            kopf = f"48 STUNDEN AB {wochentag_kurz(start.date()).upper()} {start:%H} UHR"
        _verlauf_kopf(c, M, y, w - M, kopf, daten, start)
        _verlauf(c, M, y + 12, w - M, oben_block - 12, start, daten, naechte,
                 jetzt=s.stand if heute else None)
        return c.fertig()

    # Termine im verbleibenden Platz
    y += 44
    c.text(M, y, "TERMINE", 18, True, MITTEL, sperrung=3)
    y += 10
    zh = 50
    platz = int((oben_block - 12 - y) // zh)
    liste = _zeilen(s)
    if not liste:
        c.text(M, y + 38, "Keine Termine", 30, False, MITTEL)
    else:
        zeigen = liste if len(liste) <= platz else liste[:max(0, platz - 1)]
        for zeit, titel, st in zeigen:
            _zeile(c, M, M + 128, y + 38, zeit, titel, st, 28, 30, w, M)
            y += zh
        if len(zeigen) < len(liste):
            c.text(M + 128, y + 36, f"+ {len(liste) - len(zeigen)} weitere", 26, False, MITTEL)
    return c.fertig()


# Niederschlagsbalken: auf E-Ink nach Muster statt nach Grauton unterscheiden
ART_NAME = {"rain": "Regen", "snow": "Schnee", "sleet": "Schneeregen"}


def _balken(c: Leinwand, x0: float, y0: float, x1: float, y1: float, art: str) -> None:
    """Regen grau gefuellt, Schnee weiss mit dunklem Rand, Schneeregen schraffiert mit Rand."""
    if art == "rain":
        c.rechteck(x0, y0, x1, y1, HELL)
        return
    c.d.rectangle((x0 * S, y0 * S, x1 * S, y1 * S), fill=WEISS)
    if art == "sleet":   # Linien x + y = k (von links unten nach rechts oben), auf das Rechteck begrenzt
        k = x0 + y0
        while k < x1 + y1:
            lo, hi_ = max(x0, k - y1), min(x1, k - y0)
            if lo < hi_:
                c.d.line(((lo * S, (k - lo) * S), (hi_ * S, (k - hi_) * S)), fill=DUNKEL, width=S)
            k += 5
    c.d.rectangle((x0 * S, y0 * S, x1 * S, y1 * S), outline=DUNKEL, width=round(1.5 * S))


def _verlauf_kopf(c: Leinwand, x0: float, y: float, x1: float, kopf: str,
                  daten: list, start: datetime, stunden: int = 48) -> None:
    """Ueberschrift des Verlaufs; kommt Schnee oder Schneeregen vor, rechts eine kleine Legende
    der Balkenarten (dann ohne den Zusatz 'Temperatur und Niederschlag')."""
    ende = start + timedelta(hours=stunden)
    arten = {niederschlagsart(h) for h, _, _ in daten if start < h.t <= ende and h.regen >= 0.05}
    if not arten - {"rain"}:
        c.text(x0, y, kopf + " · TEMPERATUR UND NIEDERSCHLAG", 15, True, MITTEL, sperrung=2)
        return
    c.text(x0, y, kopf, 15, True, MITTEL, sperrung=2)
    x = x1
    for art in ("sleet", "snow", "rain"):
        if art not in arten:
            continue
        b = c.text(x, y, ART_NAME[art], 16, False, DUNKEL, "rs")
        x -= b + 8
        _balken(c, x - 11, y - 13, x, y, art)
        x -= 11 + 18


def _verlauf(c: Leinwand, x0: float, y0: float, x1: float, y1: float,
             start: datetime, daten: list, naechte: list, stunden: int = 48,
             jetzt: datetime | None = None) -> None:
    """Meteogramm: Temperaturkurve (Achse links, °C) ueber Niederschlagsbalken (Achse rechts, mm),
    Nachtstunden grau hinterlegt, Wettersymbole alle 4 h, Zeitachse alle 6 h. Mit 'jetzt':
    senkrechte Linie, Vergangenheit heller, Hoechst-/Tiefstwert nur fuer die Zeit danach."""
    ende = start + timedelta(hours=stunden)
    # Temperatur gilt zum Zeitpunkt, Niederschlag fuer die Stunde davor (Bright Sky)
    pkt = [(h, sym, hell) for h, sym, hell in daten if start <= h.t <= ende]
    if len(pkt) < 6:
        c.text(x0, y0 + 50, "Keine Vorhersage", 28, False, MITTEL)
        return
    ax_l, ax_r = 40, 52
    px0, px1 = x0 + ax_l, x1 - ax_r
    sx = (px1 - px0) / stunden

    def X(t: datetime) -> float:
        return px0 + (t - start).total_seconds() / 3600 * sx

    sym_h, lab_h = 34, 26
    oben = y0 + sym_h + 8
    unten = y1 - lab_h
    p_y0, p_y1 = oben + 26, unten          # Zeichenflaeche (oben Platz fuer die Max-Beschriftung)

    # Nacht (Sonnenunter- bis -aufgang, minutengenau) hinterlegen, Tageswechsel markieren
    for von, bis in naechte:
        von, bis = max(von, start), min(bis, ende)
        if von < bis:
            c.rechteck(X(von), oben, X(bis), unten, NACHT)
    t = datetime.combine(start.date() + timedelta(days=1), datetime.min.time(), start.tzinfo)
    while t < ende:
        c.linie(X(t), oben, X(t), unten + 4, HELL, 1)
        t += timedelta(days=1)

    # --- Temperaturskala (links) mit Gitterlinien
    temps = [(h.t, h.temp) for h, _, _ in pkt if h.temp is not None]
    lo, hi_ = min(v for _, v in temps), max(v for _, v in temps)
    lo_echt = lo
    if hi_ - lo < MIN_SPANNE:   # kleine Schwankungen nicht aufblasen
        mitte = (lo + hi_) / 2
        lo, hi_ = mitte - MIN_SPANNE / 2, mitte + MIN_SPANNE / 2
    max_linien = min(6, max(2, int((p_y1 - p_y0) // 30)))   # ruhige Achse: hoechstens 7 Linien
    for schritt in (1, 2, 5, 10, 20):
        a = math.floor(lo / schritt) * schritt
        if lo_echt - a < 0.4 * schritt:
            a -= schritt          # Platz fuer die Tiefstwert-Beschriftung unter der Kurve
        b = max(math.ceil(hi_ / schritt) * schritt, a + schritt)
        if (b - a) / schritt <= max_linien:
            break

    def Y(v: float) -> float:
        return p_y1 - (v - a) / (b - a) * (p_y1 - p_y0)

    v = a
    while v <= b + 1e-9:
        c.linie(px0, Y(v), px1, Y(v), BLASS, 1)
        c.text(px0 - 6, Y(v) + 6, grad(v), 16, True, DUNKEL, "rs")
        v += schritt

    # --- Niederschlag (rechts): Balken hinter der Kurve
    mm = [(h.t, h.regen) for h, _, _ in pkt if h.t > start]
    arten = {h.t: niederschlagsart(h) for h, _, _ in pkt}
    mm_max = max((v for _, v in mm), default=0.0)
    # mindestens 2 mm/h (ab da "kraeftig"), damit leichter Regen auch klein aussieht
    oben_mm = 2.0 if mm_max <= 2 else float(math.ceil(mm_max / 2) * 2)
    for k in range(3):
        wert = oben_mm * k / 2
        yy = p_y1 - (p_y1 - p_y0) * k / 2
        c.linie(px1, yy, px1 + 4, yy, MITTEL, 1)
        c.text(px1 + 8, yy + 6, f"{zahl(wert, 1 if wert % 1 else 0)} mm/h", 14, False, MITTEL, "ls")
    for t, v in mm:
        if v < 0.05:
            continue
        hoehe = max(2.0, min(v, oben_mm) / oben_mm * (p_y1 - p_y0))
        _balken(c, X(t) - sx + 1, p_y1 - hoehe, X(t) - 1, p_y1, arten.get(t, "rain"))
    c.linie(px0, p_y1, px1, p_y1, MITTEL, 1)
    c.linie(px1, p_y0, px1, p_y1, BLASS, 1)

    # --- Jetzt-Linie (unter der Kurve, ueber den Balken)
    if jetzt is not None and start <= jetzt <= ende:
        xj = X(jetzt)
        c.linie(xj, oben, xj, unten + 4, SCHWARZ, 2)
        if xj - px0 > 50:
            c.text(xj - 5, oben + 17, "jetzt", 15, True, SCHWARZ, "rs")
        else:
            c.text(xj + 5, oben + 17, "jetzt", 15, True, SCHWARZ, "ls")

    # --- Temperaturkurve mit weissem Rand (bleibt ueber den Balken lesbar); Vergangenes heller
    linie = [(X(t) * S, Y(v) * S) for t, v in temps]
    c.d.line(linie, fill=WEISS, width=7 * S, joint="curve")
    ab = jetzt.replace(minute=0, second=0, microsecond=0) if jetzt is not None else start
    vorbei = [p for (t, _), p in zip(temps, linie) if t <= ab]
    kommt = [p for (t, _), p in zip(temps, linie) if t >= ab]
    if len(vorbei) > 1:
        c.d.line(vorbei, fill=MITTEL, width=3 * S, joint="curve")
    if len(kommt) > 1:
        c.d.line(kommt, fill=SCHWARZ, width=3 * S, joint="curve")
    zukunft = [i for i, (t, _) in enumerate(temps) if t >= ab] or list(range(len(temps)))
    imax = max(zukunft, key=lambda i: temps[i][1])
    imin = min(zukunft, key=lambda i: temps[i][1])
    for i, ueber in ((imax, True), (imin, False)):
        if i == imin and temps[imin][1] == temps[imax][1]:
            break
        x = min(max(X(temps[i][0]), px0 + 16), px1 - 16)
        yy = Y(temps[i][1]) - 10 if ueber else Y(temps[i][1]) + 26
        if not ueber and yy > p_y1 - 4:
            # unten kein Platz: neben den Tiefpunkt statt auf die Kurve
            yy = Y(temps[i][1]) + 4
            if x + 40 < px1:
                c.text(x + 10, yy, grad(temps[i][1]), 20, True, SCHWARZ, "ls")
            else:
                c.text(x - 10, yy, grad(temps[i][1]), 20, True, SCHWARZ, "rs")
            continue
        c.text(x, yy, grad(temps[i][1]), 20, True, SCHWARZ, "ms")

    # --- Symbole alle 4 Stunden, Zeitachse alle 6 Stunden
    for h, sym, _ in pkt:
        k = int((h.t - start).total_seconds() // 3600)
        if k % 4 == 2 and k + 2 <= stunden:
            c.symbol(sym, X(h.t) - sym_h / 2, y0, sym_h)
        if h.t.hour % 6 == 0 and 0 < k < stunden:
            if h.t.hour == 0:
                c.text(X(h.t), y1 - 4, wochentag_kurz(h.t.date()), 17, True, DUNKEL, "ms")
            else:
                c.text(X(h.t), y1 - 4, f"{h.t:%H}", 16, False, MITTEL, "ms")


def nachtseite(s: Seite, w: int, h: int, morgen: Seite | None) -> Image.Image:
    c = Leinwand(w, h)
    M = 36
    # Mond in der aktuellen Phase, ein paar Sterne
    if s.himmel:
        c.mond(w / 2 - 60, 34, 120, s.himmel.mond_winkel, MITTEL)
    else:
        c.symbol("moon-filled", w / 2 - 60, 34, 120)
    for x, y, g in ((170, 64, 28), (590, 50, 22), (612, 150, 32), (128, 160, 18), (478, 176, 14)):
        c.stern(x, y, g)
    c.text(w / 2, 238, "Gute Nacht", 60, True, anker="ms")
    y = 270
    frei = h - 56   # Fusszeile freihalten
    if morgen:
        t = morgen.tag
        c.linie(M, y, w - M, y)
        y += 40
        gleich = morgen.datum == s.datum      # nach Mitternacht: "heute"
        vorsilbe = "HEUTE · " if gleich else "MORGEN · "
        zeile = vorsilbe + datumszeile(morgen.datum) + (" · " + morgen.kalender.upper() if morgen.kalender else "")
        gz = 18 if c.breite(zeile, 18, True, 3) <= w - 2 * M else 15
        c.text(M, y, c.kuerzen(zeile, w - 2 * M, gz, True, 3), gz, True, MITTEL, sperrung=3)
        y += 14
        c.symbol(t.icon, M - 4, y, 96)
        temp = f"{grad(t.tmin)} bis {grad(t.tmax)}" if t.tmin is not None else "Keine Vorhersage"
        c.text(M + 112, y + 50, temp, 40, True)
        c.text(M + 112, y + 86, c.kuerzen(t.text or "", w - M - (M + 112), 26), 26, False, DUNKEL)
        y += 108
        # Frueh am Morgen (Schul- und Arbeitsweg)
        # Stundenwerte 7-9 Uhr: Niederschlag gilt fuer die Stunde davor -> deckt 6-9 Uhr ab
        frueh = [x for x in t.stunden if 7 <= x.t.hour <= 9]
        if frueh:
            t7 = next((x for x in frueh if x.t.hour == 7), frueh[0])
            _, text = zusammenfassen(frueh, lambda _: True)
            wann = "Heute früh" if gleich else "Morgen früh"
            y += 30
            b = c.text(M, y, f"{wann} 6–9 Uhr:", 26, False, DUNKEL)
            gef = gefuehlt_text(t7.temp, gefuehlt(t7.temp, t7.wind) if t7.temp is not None else None)
            c.text(M + b + 10, y, c.kuerzen(f"{grad(t7.temp)}{f' ({gef})' if gef else ''} · {text}",
                                            w - 2 * M - b - 10, 26, True), 26, True)
            y += 14
        if morgen.hinweise:
            y += 8
            y += _hinweise(c, M, y, morgen.hinweise, w - M) + 8
        hi = morgen.himmel
        y += 32
        if hi and hi.aufgang:
            c.text(M, y, f"Sonnenaufgang {hi.aufgang:%H:%M} · "
                   + (hi.mond_text if hi.mond_text[0].isupper() else f"Mond {hi.mond_text}"), 22, False, DUNKEL)
            y += 32
        planeten = []
        if s.himmel and s.himmel.spaet and not gleich:
            planeten.append("Planeten heute Nacht: " + ", ".join(f"{a} ({b})" for a, b in s.himmel.spaet)
                            + (f" · {s.himmel.sicht_spaet}" if s.himmel.sicht_spaet else ""))
        if hi and hi.morgens:
            planeten.append(("morgen früh: " if planeten else "Planeten morgen früh: ")
                            + ", ".join(f"{a} ({b})" for a, b in hi.morgens)
                            + (f" · {hi.sicht_morgens}" if hi.sicht_morgens else ""))
        for z in c.umbrechen(planeten, w - 2 * M, 22)[:2]:
            c.text(M, y, c.kuerzen(z, w - 2 * M, 22), 22, False, DUNKEL)
            y += 32
        # Himmelsereignisse und Termine (heute Nacht zaehlen die von heute, sonst die von morgen)
        liste = ([] if gleich else [z for z in _zeilen(s) if z[0] == "nachts"]) + _zeilen(morgen)
        for zeit, titel, st in liste[:2]:
            y += 4
            _zeile(c, M, M + 92, y, zeit, titel, st, 20, 22, w, M)
            y += 32
        if morgen.verlauf is None and not liste:
            c.text(M, y + 4, "Keine Termine", 26, False, MITTEL)
            y += 36
        # Verlauf fuer morgen im freien Platz
        if morgen.verlauf is not None and frei - 12 - (y + 30) >= 170:
            _, daten, naechte = morgen.verlauf
            start = datetime.combine(morgen.datum, datetime.min.time(), s.stand.tzinfo).replace(hour=6)
            start = max(start, s.stand.replace(minute=0, second=0, microsecond=0))
            stunden = int((start.replace(hour=0) + timedelta(days=1) - start).total_seconds() // 3600)
            y += 10
            c.linie(M, y, w - M, y)
            y += 34
            _verlauf_kopf(c, M, y, w - M, f"{'HEUTE' if gleich else 'MORGEN'} BIS MITTERNACHT",
                          daten, start, stunden)
            _verlauf(c, M, y + 12, w - M, frei - 10, start, daten, naechte, stunden)
        elif morgen.anziehen and y + 56 <= frei:
            y += 16
            c.text(M, y, "ANZIEHEN", 18, True, MITTEL, sperrung=3)
            y += 40
            c.text(M, y, c.kuerzen(" · ".join(morgen.anziehen), w - 2 * M, 30, True), 30, True)
    from dataclasses import replace
    _fusszeile(c, replace(s, zurueck=None, weiter=None), M)
    return c.fertig()
