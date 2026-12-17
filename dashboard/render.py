"""Erzeugt die Dashboard-Bilder fuer den Kindle.

Aufruf:  python render.py [--config config.toml] [--out out] [--jetzt 2026-12-10T21:50]

Schreibt nach <out>/:
  tag0.png ... tagN.png   Tagesseiten (0 = heute) zum Blaettern
  nacht.png               Gute-Nacht-Bild
  aktuell.png             das, was der Kindle regulaer anzeigt (nachts nacht.png, sonst tag0.png)
  status.json             Zeitpunkt und Zustand der Datenquellen
"""
from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
import tomllib
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

from himmel import berechnen as himmel_berechnen
from analysis import (ABEND_AB, WOCHENTAGE, WOLKEN_BEDECKT, WOLKEN_HEITER, WOLKEN_WOLKIG,
                      anziehen, hinweise, naechste_zeitraeume, symbol_stunde, tag_auswerten,
                      warnungen_fuer_tag)
from layout import Seite, nachtseite, tagesseite
from sources import (TZ, ferien_feiertage, luft_uba, pollen_dwd, termine_ical, uv_dwd,
                     warnungen_dwd, wetter_brightsky)

HIER = Path(__file__).resolve().parent
VERLAUF_ZURUECK = 6   # Stunden Vergangenheit im Verlauf der Startseite

log = logging.getLogger("dashboard")


def speichern(img, ziel: Path) -> None:
    """Atomar schreiben, damit der Kindle nie eine halbe Datei laedt."""
    tmp = ziel.with_suffix(".tmp.png")
    img.save(tmp, optimize=True)
    tmp.replace(ziel)


def titel_fuer(i: int, datum) -> str:
    return {0: "Heute", 1: "Morgen"}.get(i, WOCHENTAGE[datum.weekday()])


# einzelne schulfreie Tage heissen je nach Land anders
FERIEN_NAMEN = {"Unterrichtsfreier Tag": "Schulfrei", "Schulfreier Tag": "Schulfrei"}


def ferien_effektiv(ferien, feiertage):
    """Ferien auf die tatsaechlich freien Tage ausdehnen: Beginn rueckwaerts und Ende vorwaerts
    ueber Wochenenden und Feiertage des jeweiligen Landes. So sind z. B. "Mo 1.2. bis Sa 6.2."
    und "Sa 30.1. bis So 7.2." gleich. Einzelne freie Tage bleiben, wie sie sind ("am 7.5.")."""
    def frei(tag, land):
        return tag.weekday() >= 5 or any(f.land == land and f.beginn <= tag <= f.ende for f in feiertage)
    ergebnis = []
    for z in ferien:
        b, e = z.beginn, z.ende
        if b != e:
            while frei(b - timedelta(days=1), z.land):
                b -= timedelta(days=1)
            while frei(e + timedelta(days=1), z.land):
                e += timedelta(days=1)
        ergebnis.append(replace(z, beginn=b, ende=e, name=FERIEN_NAMEN.get(z.name, z.name)))
    return ergebnis


def ferientext(d, ferien, laender: list[str]) -> list[str]:
    """Schulferien am Tag d (laufend oder in hoechstens 7 Tagen), je Land der erste Treffer.
    Gleiche Termine werden zusammengefasst, abweichende mit Laenderkuerzel versehen, z. B.
    ["Weihnachtsferien ab 21.12. (ST), 23.12. (SN, TH)"]."""
    treffer = {}    # Land -> (Name, Art, Datum)
    for z in sorted(ferien, key=lambda z: z.beginn):
        if z.land in treffer:
            continue
        if z.beginn <= d <= z.ende:
            treffer[z.land] = (z.name, "", None) if z.beginn == z.ende else (z.name, "bis", z.ende)
        elif 0 < (z.beginn - d).days <= 7:
            treffer[z.land] = (z.name, "am" if z.beginn == z.ende else "ab", z.beginn)
    reihenfolge = {l: i for i, l in enumerate(laender)}
    namen: dict[str, dict] = {}     # Name -> {(Art, Datum): [Laender]}
    for land in sorted(treffer, key=lambda l: reihenfolge.get(l, 99)):
        name, art, datum = treffer[land]
        namen.setdefault(name, {}).setdefault((art, datum), []).append(land)
    teile = []
    for name, termine in namen.items():
        stuecke, vorige_art = [], None
        rang = {"": 0, "bis": 1}     # laufende zuerst, dann nach Datum
        for (art, datum), ls in sorted(termine.items(),
                                       key=lambda t: (rang.get(t[0][0], 2), t[0][1] or date.min)):
            s = "" if datum is None else f"{datum.day}.{datum.month}."
            if art and art != vorige_art:
                s = f"{art} {s}"
            vorige_art = art
            if len(laender) > 1 and len(ls) < len(laender):
                s = f"{s} ({', '.join(l.split('-')[-1] for l in ls)})".strip()
            stuecke.append(s)
        teile.append(f"{name} {', '.join(stuecke)}".strip())
    return teile


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(HIER / "config.toml"))
    ap.add_argument("--out", default=str(HIER / "out"))
    ap.add_argument("--jetzt", help="Zeitpunkt simulieren (ISO, Ortszeit), nur zum Testen")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    cfg = tomllib.loads(Path(args.config).read_text(encoding="utf-8"))
    ort, anz = cfg["ort"], cfg.get("anzeige", {})
    breite, hoehe = anz.get("breite", 758), anz.get("hoehe", 1024)
    tage = anz.get("tage", 4)
    nacht_von, nacht_bis = anz.get("nacht_von", 22), anz.get("nacht_bis", 6)
    abruf_minute = anz.get("abruf_minute", 5)
    cache = Path(cfg.get("cache", HIER / "cache"))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    jetzt = datetime.fromisoformat(args.jetzt).replace(tzinfo=TZ) if args.jetzt else datetime.now(TZ)
    heute = jetzt.date()
    veraltet: list[str] = []
    status: dict = {"erzeugt": jetzt.isoformat(timespec="seconds"), "quellen": {}}

    def merke(name: str, abruf) -> None:
        status["quellen"][name] = {"stand": abruf.stand.isoformat(timespec="seconds"),
                                   "veraltet": abruf.veraltet}
        if abruf.veraltet:
            veraltet.append(name)

    # --- Daten holen (jede Quelle einzeln; ein Ausfall soll das Bild nicht verhindern)
    stunden, warnungen, pollen, termine = [], [], {}, []
    try:
        stunden, a = wetter_brightsky(ort["lat"], ort["lon"], heute, tage + 2, cache)
        merke("Wetter", a)
    except Exception as e:  # noqa: BLE001
        log.error("Wetter: %s", e)
        veraltet.append("Wetter")
    try:
        warnungen, a = warnungen_dwd(ort["lat"], ort["lon"], cache)
        merke("Warnungen", a)
    except Exception as e:  # noqa: BLE001
        log.error("Warnungen: %s", e)
        veraltet.append("Warnungen")
    if ort.get("pollen_region"):
        try:
            pollen, a = pollen_dwd(int(ort["pollen_region"]), cache)
            merke("Pollen", a)
        except Exception as e:  # noqa: BLE001
            log.error("Pollen: %s", e)
    uv, luft, zeitraeume = {}, None, []
    if ort.get("uv_stadt"):
        try:
            uv, a = uv_dwd(ort["uv_stadt"], cache)
            merke("UV", a)
        except Exception as e:  # noqa: BLE001
            log.error("UV: %s", e)
    if ort.get("luft_station"):
        try:
            luft, a = luft_uba(int(ort["luft_station"]), heute, cache)
            merke("Luft", a)
            if jetzt - luft.ende > timedelta(hours=6):
                luft = None   # zu alt, nicht anzeigen
        except Exception as e:  # noqa: BLE001
            log.error("Luft: %s", e)
    if ort.get("bundesland"):
        try:
            zeitraeume, abrufe = ferien_feiertage(ort["bundesland"], heute, cache,
                                                  ort.get("ferien_laender"))
            for a in abrufe:
                merke("Ferien", a)
        except Exception as e:  # noqa: BLE001
            log.error("Ferien/Feiertage: %s", e)

    feiertage = [z for z in zeitraeume if not z.schulferien]
    ferien = ferien_effektiv([z for z in zeitraeume if z.schulferien], feiertage)

    def kalendertext(d) -> str:
        teile = [z.name for z in feiertage
                 if z.land == ort.get("bundesland") and z.beginn <= d <= z.ende]
        teile += ferientext(d, ferien, ort.get("ferien_laender") or [ort.get("bundesland", "")])
        return " · ".join(teile)

    # Mittelteil der Tagesseite: "wetter" (48-Stunden-Verlauf) oder "termine" (Kalender)
    mitte = anz.get("mitte", "wetter")
    quellen = cfg.get("kalender", {}).get("quellen", []) if mitte == "termine" else []
    if quellen:
        try:
            termine, abrufe = termine_ical(quellen, heute, tage, cache, HIER)
            for a in abrufe:
                merke("Kalender", a)
        except Exception as e:  # noqa: BLE001
            log.error("Kalender: %s", e)
            veraltet.append("Kalender")

    himmel = {}
    try:
        himmel = himmel_berechnen(ort["lat"], ort["lon"], heute, tage + 2, cache)
    except Exception as e:  # noqa: BLE001
        log.error("Himmel: %s", e)

    def hell(t: datetime) -> bool:
        hi = himmel.get(t.date())
        if hi and hi.aufgang and hi.untergang:
            return hi.aufgang <= t < hi.untergang
        return 7 <= t.hour < 17

    symbole = [(h, symbol_stunde(h, not hell(h.t)), hell(h.t)) for h in stunden]
    # Naechte (Sonnenuntergang bis -aufgang) minutengenau fuer den Wetterverlauf
    tage_h = sorted(himmel)
    naechte = []
    if tage_h and himmel[tage_h[0]].aufgang:
        naechte.append((himmel[tage_h[0]].aufgang - timedelta(hours=12), himmel[tage_h[0]].aufgang))
    for d in tage_h:
        n = himmel.get(d + timedelta(days=1))
        if himmel[d].untergang and n and n.aufgang:
            naechte.append((himmel[d].untergang, n.aufgang))

    # Bewoelkung zu Himmelsereignissen und Planeten (nur im Vorhersagezeitraum)
    wolken_h = {h.t: h.wolken for h in stunden if h.wolken is not None}

    def sicht(von: datetime, bis: datetime) -> str:
        w = [v for t, v in wolken_h.items() if von <= t <= bis]
        if not w:
            return ""
        m = sum(w) / len(w)
        return ("bedeckt" if m >= WOLKEN_BEDECKT else "wolkig" if m >= WOLKEN_WOLKIG
                else "meist klar" if m >= WOLKEN_HEITER else "klar")

    for d, hi in himmel.items():
        abend = datetime.combine(d, datetime.min.time(), TZ).replace(hour=22)
        for e in hi.ereignisse:
            if e.zeit is not None:
                e.sicht = sicht(e.zeit - timedelta(hours=1), e.zeit + timedelta(hours=1))
            elif e.zeit_text == "nachts":
                e.sicht = sicht(abend, abend + timedelta(hours=6))
        if hi.spaet:
            hi.sicht_spaet = sicht(abend - timedelta(hours=1), abend + timedelta(hours=1))
        if hi.morgens and hi.aufgang:
            hi.sicht_morgens = sicht(hi.aufgang - timedelta(hours=2), hi.aufgang)

    # --- Seiten bauen
    seiten: list[Seite] = []
    alle = [tag_auswerten(stunden, heute + timedelta(days=i), jetzt if i == 0 else None, hell)
            for i in range(tage + 1)]
    for i in range(tage):
        datum = heute + timedelta(days=i)
        tag = alle[i]
        start = datetime.combine(datum, datetime.min.time(), TZ)
        ende = start + timedelta(days=1)
        t_tag = [t for t in termine if t.beginn < ende and t.ende > start
                 or (t.beginn == t.ende == start)]
        # Reihenfolge: ganztaegig, dann vom Vortag fortlaufend, dann nach Uhrzeit
        t_tag.sort(key=lambda t: (0 if t.ganztags else 1 if t.beginn < start else 2, t.beginn, t.titel))
        seiten.append(Seite(
            datum=datum, titel=titel_fuer(i, datum), tag=tag, termine=t_tag,
            warnungen=warnungen_fuer_tag(warnungen, datum, jetzt),
            anziehen=anziehen(tag) if anz.get("anziehen", False) else [],
            pollen=pollen.get(datum, []),
            ort=ort.get("name", ""), stand=jetzt, veraltet=sorted(set(veraltet)),
            zurueck=heute + timedelta(days=i - 1) if i > 0 else None,
            weiter=heute + timedelta(days=i + 1) if i < tage - 1 else None,
            himmel=himmel.get(datum),
            kalender=kalendertext(datum),
            hinweise=hinweise(tag, uv.get(datum), luft if i == 0 else None, pollen.get(datum, [])),
            ausblick=alle[1:4] if i == 0 and anz.get("ausblick", True) else [],
            zeitraeume=naechste_zeitraeume(stunden, jetzt, hell)
            if i == 0 and jetzt.hour >= ABEND_AB else [],
            # heute: 6 Stunden zurueck (Messwerte) und der Rest voraus, mit Linie "jetzt"
            verlauf=None if mitte == "termine" else (
                max(jetzt.replace(minute=0, second=0, microsecond=0) - timedelta(hours=VERLAUF_ZURUECK),
                    stunden[0].t if stunden else jetzt) if i == 0
                else start.replace(hour=6), symbole, naechte),
        ))

    for i, s in enumerate(seiten):
        speichern(tagesseite(s, breite, hoehe), out / f"tag{i}.png")
    # Nachts zeigt das Gute-Nacht-Bild schon den naechsten Morgen; nach Mitternacht ist das "heute".
    nach_mitternacht = jetzt.hour < nacht_bis
    morgen = seiten[0] if nach_mitternacht else (seiten[1] if len(seiten) > 1 else None)
    speichern(nachtseite(seiten[0], breite, hoehe, morgen), out / "nacht.png")

    # Tag oder Nacht nach dem naechsten Abruf des Kindle (zu Minute abruf_minute): das Bild
    # von 21:45 holt er um 22:05 und zeigt es in der Nachtruhe bis 6:05. Auch das Reservebild
    # von 21:15 ist schon das Nachtbild, falls der Lauf um 21:45 ausfaellt.
    anzeige = jetzt.replace(minute=abruf_minute, second=0, microsecond=0)
    if anzeige <= jetzt:
        anzeige += timedelta(hours=1)
    nachts = anzeige.hour >= nacht_von or anzeige.hour < nacht_bis
    shutil.copyfile(out / ("nacht.png" if nachts else "tag0.png"), out / "aktuell.tmp.png")
    (out / "aktuell.tmp.png").replace(out / "aktuell.png")
    status["veraltet"] = sorted(set(veraltet))
    status["aktuell"] = "nacht" if nachts else "tag0"
    (out / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("Fertig: %d Tagesseiten + Nachtbild in %s (aktuell = %s)", tage, out, status["aktuell"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
