"""Datenquellen: Wetter (Bright Sky / DWD), DWD-Warnungen, DWD-Pollenflug, Kalender (iCal).

Jeder Abruf wird zwischengespeichert. Faellt eine Quelle aus, wird der letzte
erfolgreiche Stand verwendet und als "veraltet" markiert.
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests

TZ = ZoneInfo("Europe/Berlin")
HEADERS = {"User-Agent": "kindle-dashboard/0.1"}
log = logging.getLogger(__name__)


@dataclass
class Abruf:
    """Ergebnis eines Abrufs: Rohdaten, Zeitpunkt des Datenstands, veraltet ja/nein."""
    inhalt: bytes
    stand: datetime
    veraltet: bool


def _pruefen(cache: Path, inhalt: bytes) -> None:
    """Wirft ValueError, wenn der Inhalt nicht zum Dateityp passt (dann bleibt der alte Cache)."""
    if cache.suffix == ".json":
        json.loads(inhalt)
    elif cache.suffix == ".ics" and b"BEGIN:VCALENDAR" not in inhalt[:2000]:
        raise ValueError("kein iCalendar")


def abrufen(url: str, cache: Path, params: dict | None = None,
            headers: dict | None = None, timeout: int = 20) -> Abruf:
    """Laedt eine URL. Bei Fehler wird der Cache verwendet (sofern vorhanden)."""
    host = urlsplit(url).netloc  # nie die ganze URL loggen (iCal-Links sind geheim)
    try:
        r = requests.get(url, params=params, headers={**HEADERS, **(headers or {})},
                         timeout=timeout)
        r.raise_for_status()
        _pruefen(cache, r.content)       # Wartungsseite o. ae. nicht als Cache speichern
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(cache.suffix + ".tmp")
        tmp.write_bytes(r.content)
        tmp.replace(cache)
        veraltet = False
    except Exception as e:  # noqa: BLE001 - jede Stoerung soll auf den Cache zurueckfallen
        # Nur Fehlertyp/Statuscode melden: die Exception-Texte von requests enthalten die URL
        # (bei iCal-Links samt geheimem Schluessel).
        grund = type(e).__name__
        if isinstance(e, requests.HTTPError) and e.response is not None:
            grund += f" {e.response.status_code}"
        if not cache.exists():
            raise RuntimeError(f"Abruf von {host} fehlgeschlagen ({grund}), kein Cache vorhanden") from None
        log.warning("Abruf von %s fehlgeschlagen (%s) - nutze Cache", host, grund)
        veraltet = True
    stand = datetime.fromtimestamp(cache.stat().st_mtime, TZ)
    return Abruf(cache.read_bytes(), stand, veraltet)


# --------------------------------------------------------------------------- Wetter

@dataclass
class Stunde:
    t: datetime
    temp: float | None
    regen: float           # Niederschlag in mm in dieser Stunde
    regen_wkt: int | None  # Niederschlagswahrscheinlichkeit in %
    wind: float | None     # km/h
    boeen: float | None    # km/h
    icon: str | None       # Bright-Sky-Icon, z. B. "rain", "partly-cloudy-day" (nur Rueckfall)
    zustand: str | None = None   # Bright Sky "condition": dry, fog, rain, sleet, snow, hail, thunderstorm
    wolken: float | None = None  # Bewoelkung in %
    sonne: float | None = None   # Sonnenscheindauer in Minuten (Stunde vor dem Zeitstempel)


def wetter_brightsky(lat: float, lon: float, start: date, tage: int, cache_dir: Path):
    """Stundenwerte von Bright Sky (DWD: Messwerte + MOSMIX-Vorhersage)."""
    params = {
        "lat": lat, "lon": lon,
        "date": start.isoformat(),
        "last_date": (start + timedelta(days=tage)).isoformat(),
        "tz": "Europe/Berlin",
    }
    a = abrufen("https://api.brightsky.dev/weather", cache_dir / "wetter.json", params=params)
    daten = json.loads(a.inhalt)
    stunden = []
    for w in daten.get("weather", []):
        stunden.append(Stunde(
            t=datetime.fromisoformat(w["timestamp"]).astimezone(TZ),
            temp=w.get("temperature"),
            regen=w.get("precipitation") or 0.0,
            regen_wkt=w.get("precipitation_probability"),
            wind=w.get("wind_speed"),
            boeen=w.get("wind_gust_speed"),
            icon=w.get("icon"),
            zustand=w.get("condition"),
            wolken=w.get("cloud_cover"),
            sonne=w.get("sunshine"),
        ))
    return stunden, a


# --------------------------------------------------------------------------- Warnungen

@dataclass
class Warnung:
    beginn: datetime
    ende: datetime | None
    stufe: str      # minor, moderate, severe, extreme
    ereignis: str   # z. B. "WINDBÖEN"
    titel: str


STUFE_RANG = {"minor": 1, "moderate": 2, "severe": 3, "extreme": 4}


def warnungen_dwd(lat: float, lon: float, cache_dir: Path):
    """Amtliche DWD-Warnungen fuer die Warnzelle am Standort (ueber Bright Sky)."""
    a = abrufen("https://api.brightsky.dev/alerts", cache_dir / "warnungen.json",
                params={"lat": lat, "lon": lon, "tz": "Europe/Berlin"})
    daten = json.loads(a.inhalt)
    liste = []
    for w in daten.get("alerts", []):
        if w.get("status") != "actual":
            continue
        beginn = w.get("onset") or w.get("effective")
        liste.append(Warnung(
            beginn=datetime.fromisoformat(beginn).astimezone(TZ),
            ende=datetime.fromisoformat(w["expires"]).astimezone(TZ) if w.get("expires") else None,
            stufe=w.get("severity") or "minor",
            ereignis=(w.get("event_de") or "").strip(),
            titel=(w.get("headline_de") or "").strip(),
        ))
    return liste, a


# --------------------------------------------------------------------------- Pollen

POLLEN_NAMEN = {
    "Hasel": "Hasel", "Erle": "Erle", "Esche": "Esche", "Birke": "Birke",
    "Graeser": "Gräser", "Roggen": "Roggen", "Beifuss": "Beifuß", "Ambrosia": "Ambrosia",
}
# Werte laut DWD-Legende; Anzeigetexte gekuerzt
POLLEN_STUFE = {
    "0": (0, None), "0-1": (1, "kaum"), "1": (2, "gering"), "1-2": (3, "gering–mittel"),
    "2": (4, "mittel"), "2-3": (5, "mittel–hoch"), "3": (6, "hoch"),
}
POLLEN_TAGE = {"today": 0, "tomorrow": 1, "dayafter_to": 2}


def pollen_dwd(region_id: int, cache_dir: Path):
    """Pollenflug-Gefahrenindex des DWD. Liefert {datum: [(name, rang, text), ...]}."""
    a = abrufen("https://opendata.dwd.de/climate_environment/health/alerts/s31fg.json",
                cache_dir / "pollen.json")
    daten = json.loads(a.inhalt)
    # "last_update": "2026-12-10 11:00 Uhr" -> "today" bezieht sich auf dieses Datum
    basis = datetime.strptime(daten["last_update"][:10], "%Y-%m-%d").date()
    ergebnis: dict[date, list] = {}
    for r in daten.get("content", []):
        if r.get("partregion_id") != region_id and not (
                r.get("partregion_id") == -1 and r.get("region_id") == region_id):
            continue
        for art, werte in r.get("Pollen", {}).items():
            for schluessel, offset in POLLEN_TAGE.items():
                rang, text = POLLEN_STUFE.get(werte.get(schluessel, "0"), (0, None))
                if rang > 0:
                    tag = basis + timedelta(days=offset)
                    ergebnis.setdefault(tag, []).append((POLLEN_NAMEN.get(art, art), rang, text))
    for liste in ergebnis.values():
        liste.sort(key=lambda x: -x[1])
    return ergebnis, a


# --------------------------------------------------------------------------- UV, Luft, Ferien

def uv_dwd(stadt: str, cache_dir: Path):
    """UV-Gefahrenindex des DWD (erwartetes Tagesmaximum, ganze Zahl) fuer heute, morgen,
    uebermorgen. Liefert {datum: wert}. Bezug: 'forecast_day' = heute."""
    a = abrufen("https://opendata.dwd.de/climate_environment/health/alerts/uvi.json",
                cache_dir / "uvi.json")
    daten = json.loads(a.inhalt)
    basis = date.fromisoformat(daten["forecast_day"][:10])
    for e in daten.get("content", []):
        if e.get("city") == stadt:
            return {basis + timedelta(days=o): int(e["forecast"][k])
                    for k, o in POLLEN_TAGE.items() if k in e.get("forecast", {})}, a
    raise RuntimeError(f"UV-Index: Stadt {stadt!r} nicht in uvi.json")


# Luftqualitaetsindex des Umweltbundesamts: fuenf Klassen von "sehr gut" bis "sehr schlecht"
# (umweltbundesamt.de/berechnungsgrundlagen-luftqualitaetsindex). Zuordnung 0..4 abgeleitet:
# die API liefert auch den Wert 0.
LUFT_KLASSEN = ["sehr gut", "gut", "mäßig", "schlecht", "sehr schlecht"]
LUFT_STOFFE = {1: "Feinstaub (PM10)", 3: "Ozon", 5: "Stickstoffdioxid", 9: "Feinstaub (PM2,5)"}


@dataclass
class Luft:
    ende: datetime          # Ende der Messstunde
    index: int              # 0 = sehr gut ... 4 = sehr schlecht
    stoff: str | None       # Schadstoff mit der schlechtesten Einstufung

    @property
    def text(self) -> str:
        return LUFT_KLASSEN[self.index] if 0 <= self.index < len(LUFT_KLASSEN) else "?"


def luft_uba(station: int, heute: date, cache_dir: Path):
    """Aktuellster Luftqualitaetsindex einer UBA-Messstation."""
    params = {"date_from": (heute - timedelta(days=1)).isoformat(), "time_from": 1,
              "date_to": heute.isoformat(), "time_to": 24, "station": station, "lang": "de"}
    a = abrufen("https://luftdaten.umweltbundesamt.de/api/air-data/v4/airquality/json",
                cache_dir / "luft.json", params=params)
    zeilen = json.loads(a.inhalt).get("data", {}).get(str(station), {})
    if not zeilen:
        raise RuntimeError("Luftqualitaet: keine Daten")
    # Zeile: [Ende (MEZ), Gesamtindex, unvollstaendig, [Stoff-ID, Wert, Index, y], ...]
    z = zeilen[max(zeilen)]
    # Ende der letzten Tagesstunde steht als "JJJJ-MM-TT 24:00:00" da (strptime kennt kein 24 Uhr)
    tag, uhr = z[0].split()
    if uhr.startswith("24:"):
        ende = datetime.strptime(tag, "%Y-%m-%d") + timedelta(days=1)
    else:
        ende = datetime.strptime(z[0], "%Y-%m-%d %H:%M:%S")
    ende = ende.replace(tzinfo=timezone(timedelta(hours=1)))
    stoffe = [k for k in z[3:] if isinstance(k, list) and len(k) >= 3]
    schlimmster = max(stoffe, key=lambda k: k[2], default=None)
    stoff = LUFT_STOFFE.get(int(schlimmster[0])) if schlimmster and schlimmster[2] > 0 else None
    return Luft(ende.astimezone(TZ), int(z[1]), stoff), a


@dataclass
class Zeitraum:
    beginn: date
    ende: date              # einschliesslich
    name: str
    schulferien: bool
    land: str = ""          # z. B. "DE-ST"


def ferien_feiertage(region: str, start: date, cache_dir: Path, ferien_laender: list[str] | None = None):
    """Feiertage und Schulferien von openholidaysapi.org, z. B. region='DE-SN'.
    Schulferien fuer ferien_laender (sonst region); Feiertage fuer region und dieselben Laender
    (jeder Zeitraum traegt sein Land; angezeigt werden nur die Feiertage von region, die anderen
    dienen dazu, Ferienbeginn und -ende auf die tatsaechlich freien Tage auszudehnen)."""
    ergebnis: list[Zeitraum] = []
    abrufe = []
    von, bis = start - timedelta(days=40), start + timedelta(days=60)
    ferien = ferien_laender or [region]
    fehler = 0
    auftraege = [("PublicHolidays", False, land) for land in [region] + [l for l in ferien if l != region]]
    auftraege += [("SchoolHolidays", True, land) for land in ferien]
    for art, schul, land in auftraege:
        # Dateiname wie bisher fuer das eigene Land, damit der vorhandene Cache weiter passt
        datei = f"{art.lower()}.json" if land == region else f"{art.lower()}-{land.lower()}.json"
        try:
            a = abrufen(f"https://openholidaysapi.org/{art}", cache_dir / datei,
                        params={"countryIsoCode": land[:2], "subdivisionCode": land,
                                "validFrom": von.isoformat(), "validTo": bis.isoformat(),
                                "languageIsoCode": "DE"})
            eintraege = json.loads(a.inhalt)
        except Exception as err:  # noqa: BLE001 - ein Land ohne Daten soll die anderen nicht mitreissen
            log.error("%s %s: %s", art, land, err)
            fehler += 1
            continue
        abrufe.append(a)
        for e in eintraege:
            name = next((n["text"] for n in e.get("name", []) if n.get("language") == "DE"), "")
            ergebnis.append(Zeitraum(date.fromisoformat(e["startDate"]), date.fromisoformat(e["endDate"]),
                                     name, schul, land))
    if fehler == len(auftraege):
        raise RuntimeError("Feiertage/Ferien: kein Abruf erfolgreich")
    return ergebnis, abrufe


# --------------------------------------------------------------------------- Kalender

@dataclass
class Termin:
    beginn: datetime
    ende: datetime
    ganztags: bool
    titel: str


def _als_datetime(wert, ende: bool = False) -> tuple[datetime, bool]:
    """iCal-Datum/-Zeit -> (aware datetime in Europe/Berlin, ganztags?)."""
    if isinstance(wert, datetime):
        if wert.tzinfo is None:
            wert = wert.replace(tzinfo=TZ)
        return wert.astimezone(TZ), False
    return datetime.combine(wert, time(0, 0), TZ), True  # reines Datum


def termine_ical(quellen: list[str], start: date, tage: int, cache_dir: Path, basis: Path):
    """Termine aus iCal-Links (z. B. veroeffentlichter Outlook-Kalender) oder .ics-Dateien."""
    import icalendar
    import recurring_ical_events

    von = datetime.combine(start, time(0, 0), TZ)
    bis = von + timedelta(days=tage)
    termine: list[Termin] = []
    abrufe: list[Abruf] = []
    for quelle in quellen:
        if quelle.startswith(("http://", "https://", "webcal://")):
            url = "https://" + quelle[len("webcal://"):] if quelle.startswith("webcal://") else quelle
            name = hashlib.sha1(url.encode()).hexdigest()[:12]
            a = abrufen(url, cache_dir / f"kalender-{name}.ics")
        else:
            pfad = (basis / quelle) if not Path(quelle).is_absolute() else Path(quelle)
            a = Abruf(pfad.read_bytes(), datetime.fromtimestamp(pfad.stat().st_mtime, TZ), False)
        abrufe.append(a)
        kal = icalendar.Calendar.from_ical(a.inhalt)
        for ev in recurring_ical_events.of(kal).between(von, bis):
            if str(ev.get("STATUS", "")).upper() == "CANCELLED":
                continue
            beginn, ganztags = _als_datetime(ev["DTSTART"].dt)
            if ev.get("DTEND") is not None:
                ende, _ = _als_datetime(ev["DTEND"].dt)
            elif ev.get("DURATION") is not None:
                ende = beginn + ev["DURATION"].dt
            else:
                ende = beginn + (timedelta(days=1) if ganztags else timedelta(0))
            titel = str(ev.get("SUMMARY", "")).strip() or "(ohne Titel)"
            termine.append(Termin(beginn, ende, ganztags, titel))
    termine.sort(key=lambda t: (t.beginn, not t.ganztags, t.titel))
    return termine, abrufe
