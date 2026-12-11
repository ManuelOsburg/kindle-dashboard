"""Selbst gezeichnete Wetter-Icons (schwarze Linien auf weiss), passend fuer E-Ink.

Namen wie bei Bright Sky: clear-day, clear-night, partly-cloudy-day, partly-cloudy-night,
cloudy, fog, wind, rain, sleet, snow, hail, thunderstorm; dazu eigene:
mostly-clear-day/-night (heiter) und rain-/snow-/sleet-showers-day/-night (zeitweise).
"""
from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter


class _Icon:
    def __init__(self, px: int):
        self.n = px
        # kleine Symbole (Verlauf, 3-Tage-Streifen) brauchen relativ kraeftigere Linien,
        # sonst werden sie nach dem Verkleinern duenn und grau
        self.klein = px <= 80
        self.lw = max(2, round(px * (0.075 if self.klein else 0.05)))
        self.img = Image.new("L", (px, px), 0)  # 255 = Tinte

    def p(self, x: float, y: float) -> tuple[float, float]:
        return x * self.n, y * self.n

    def maske(self) -> tuple[Image.Image, ImageDraw.ImageDraw]:
        m = Image.new("L", (self.n, self.n), 0)
        return m, ImageDraw.Draw(m)

    def tinte(self, m: Image.Image) -> None:
        self.img = ImageChops.lighter(self.img, m)

    def radieren(self, m: Image.Image) -> None:
        self.img = ImageChops.subtract(self.img, m)

    def umriss(self, flaeche: Image.Image) -> Image.Image:
        k = 2 * self.lw + 1
        return ImageChops.subtract(flaeche, flaeche.filter(ImageFilter.MinFilter(k)))

    def linie(self, d: ImageDraw.ImageDraw, pts, breite: float | None = None) -> None:
        w = breite or self.lw
        pts = [self.p(*q) for q in pts]
        d.line(pts, fill=255, width=round(w), joint="curve")
        for x, y in (pts[0], pts[-1]):
            d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=255)

    # ---------------------------------------------------------------- Formen
    def wolke(self, x0, y0, x1, y1) -> None:
        """Wolke im Rechteck (relativ 0..1): verdeckt Dahinterliegendes, zeichnet Umriss."""
        f, d = self.maske()
        w, h = x1 - x0, y1 - y0
        X = lambda v: (x0 + v * w) * self.n  # noqa: E731
        Y = lambda v: (y0 + v * h) * self.n  # noqa: E731
        d.rounded_rectangle((X(0), Y(0.48), X(1), Y(1)), radius=(0.26 * h) * self.n, fill=255)
        d.ellipse((X(0.06), Y(0.28), X(0.48), Y(0.92)), fill=255)
        d.ellipse((X(0.28), Y(0.0), X(0.80), Y(0.80)), fill=255)
        d.ellipse((X(0.56), Y(0.30), X(0.98), Y(0.90)), fill=255)
        # Dahinterliegendes (Sonne, Mond) mit etwas Abstand wegnehmen, damit Strahlen nicht
        # am Wolkenrand kleben
        self.radieren(f.filter(ImageFilter.MaxFilter(2 * self.lw + 1)))
        self.tinte(self.umriss(f))

    def sonne(self, cx, cy, r, strahlen=True, ohne: tuple = ()) -> None:
        """Sonne mit 8 Strahlen; ohne: Nummern weggelassener Strahlen (0 = rechts, 1 = rechts unten ...)."""
        m, d = self.maske()
        x, y = self.p(cx, cy)
        R = r * self.n
        d.ellipse((x - R, y - R, x + R, y + R), outline=255, width=self.lw)
        if strahlen:
            for i in range(8):
                if i in ohne:
                    continue
                a = i * math.pi / 4
                self.linie(d, [(cx + math.cos(a) * r * 1.45, cy + math.sin(a) * r * 1.45),
                               (cx + math.cos(a) * r * 1.95, cy + math.sin(a) * r * 1.95)])
        self.tinte(m)

    def mond(self, cx, cy, r, gefuellt=True) -> None:
        """Gefuellte Sichel (als Umriss wird sie klein zur Doppellinie)."""
        f, d = self.maske()
        x, y, R = cx * self.n, cy * self.n, r * self.n
        d.ellipse((x - R, y - R, x + R, y + R), fill=255)
        d.ellipse((x - R * 0.35, y - R * 1.15, x + R * 1.65, y + R * 0.85), fill=0)
        self.radieren(f)
        self.tinte(f)

    def tropfen(self, x, y, laenge=0.13) -> None:
        m, d = self.maske()
        if self.klein:
            laenge = 0.17
        self.linie(d, [(x + 0.04, y), (x - 0.02, y + laenge)])
        self.tinte(m)

    def flocke(self, x, y, r=0.05) -> None:
        m, d = self.maske()
        if self.klein:
            r = 0.075
        for i in range(3):
            a = i * math.pi / 3 + math.pi / 2
            self.linie(d, [(x - math.cos(a) * r, y - math.sin(a) * r),
                           (x + math.cos(a) * r, y + math.sin(a) * r)], self.lw * 0.8)
        self.tinte(m)

    def korn(self, x, y, r=0.045) -> None:
        m, d = self.maske()
        if self.klein:
            r = 0.065
        X, Y, R = x * self.n, y * self.n, r * self.n
        d.ellipse((X - R, Y - R, X + R, Y + R), fill=255)
        self.tinte(m)

    def niederschlag(self, art: str, dx: float = 0.0, dy: float = 0.0) -> None:
        if art == "rain":
            for x, y in ((0.30, 0.70), (0.50, 0.76), (0.70, 0.70)):
                self.tropfen(x + dx, y + dy)
        elif art == "snow":
            for x, y in ((0.28, 0.78), (0.52, 0.86), (0.76, 0.78)):
                self.flocke(x + dx, y + dy)
        elif art == "sleet":
            self.tropfen(0.32 + dx, 0.70 + dy)
            self.flocke(0.52 + dx, 0.84 + dy)
            self.tropfen(0.68 + dx, 0.70 + dy)
        elif art == "hail":
            for x, y in ((0.28, 0.78), (0.50, 0.88), (0.72, 0.78)):
                self.korn(x + dx, y + dy)

    def blitz(self) -> None:
        m, d = self.maske()
        pts = [(0.52, 0.56), (0.40, 0.78), (0.50, 0.78), (0.44, 0.97), (0.64, 0.70), (0.53, 0.70), (0.60, 0.56)]
        d.polygon([self.p(*q) for q in pts], fill=255)
        self.tinte(m)


def icon(name: str | None, px: int) -> Image.Image:
    """Liefert eine 'L'-Maske (255 = Tinte) der Groesse px x px."""
    i = _Icon(px)
    n = name or "cloudy"
    oben = (0.06, 0.12, 0.94, 0.62)  # Wolke ueber Niederschlag
    if n == "clear-day":
        i.sonne(0.5, 0.5, 0.2)
    elif n == "clear-night":
        i.mond(0.5, 0.5, 0.3)
    elif n == "moon-filled":
        i.mond(0.5, 0.5, 0.36, gefuellt=True)
    elif n == "partly-cloudy-day":
        i.sonne(0.32, 0.31, 0.15)
        i.wolke(0.2, 0.42, 0.98, 0.86)
    elif n == "partly-cloudy-night":
        i.mond(0.33, 0.31, 0.2)
        i.wolke(0.2, 0.42, 0.98, 0.86)
    elif n == "mostly-clear-day":
        i.sonne(0.36, 0.34, 0.18, ohne=(1,))
        i.wolke(0.47, 0.54, 0.98, 0.88)
    elif n == "mostly-clear-night":
        i.mond(0.37, 0.35, 0.26)
        i.wolke(0.47, 0.54, 0.98, 0.88)
    elif n.endswith(("-showers-day", "-showers-night")):
        art = n.split("-")[0]
        if n.endswith("day"):
            i.sonne(0.25, 0.21, 0.12)
        else:
            i.mond(0.25, 0.21, 0.16)
        i.wolke(0.18, 0.27, 0.98, 0.67)
        i.niederschlag(art, 0.06, 0.04)
    elif n == "fog":
        m, d = i.maske()
        for k, (a, b) in enumerate([(0.12, 0.78), (0.22, 0.88), (0.12, 0.70), (0.30, 0.88)]):
            i.linie(d, [(a, 0.28 + k * 0.15), (b, 0.28 + k * 0.15)])
        i.tinte(m)
    elif n == "wind":
        m, d = i.maske()
        for y, l in ((0.33, 0.62), (0.5, 0.8), (0.67, 0.52)):
            i.linie(d, [(0.1, y), (0.1 + l, y)])
            r = 0.08
            X, Y = (0.1 + l) * px, (y - r) * px
            d.arc((X - r * px, Y - r * px, X + r * px, Y + r * px), -180, 90, fill=255, width=i.lw)
        i.tinte(m)
    elif n in ("rain", "snow", "sleet", "hail"):
        i.wolke(*oben)
        i.niederschlag(n)
    elif n == "thunderstorm":
        i.wolke(*oben)
        i.blitz()
    else:  # cloudy und Unbekanntes
        i.wolke(0.06, 0.22, 0.94, 0.78)
    return i.img


def stern(px: int) -> Image.Image:
    """Kleiner vierzackiger Stern (fuer das Gute-Nacht-Bild)."""
    m = Image.new("L", (px, px), 0)
    d = ImageDraw.Draw(m)
    c, a, b = px / 2, px / 2, px * 0.12
    d.polygon([(c, c - a), (c + b, c - b), (c + a, c), (c + b, c + b),
               (c, c + a), (c - b, c + b), (c - a, c), (c - b, c - b)], fill=255)
    return m
