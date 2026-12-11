# Kindle-Dashboard

Ein alter Kindle Paperwhite (6. Generation, Jailbreak) als E-Ink-Wetter-Dashboard für Leipzig.

- `dashboard/` – Python-Programm, das die Bilder rendert (758 × 1024, Graustufen):
  Wetter und Warnungen (DWD über [Bright Sky](https://brightsky.dev)), Pollenflug und UV-Index (DWD),
  Luftqualität (Umweltbundesamt), Feiertage und Schulferien ([OpenHolidays](https://www.openholidaysapi.org)),
  Sonne, Mond und Planeten ([Skyfield](https://rhodesmill.org/skyfield/)), Sternschnuppen (IMO-Kalender).
- `.github/workflows/dashboard.yml` – rendert stündlich und veröffentlicht die Bilder auf GitHub Pages.
- `kindle/` – Shell-Skripte für den Kindle: weckt ihn stündlich, holt die Bilder, zeigt sie an und
  legt ihn wieder schlafen; Blättern per Antippen nach Druck auf die Ein/Aus-Taste.

Lokal rendern: `pip install -r dashboard/requirements.txt`, dann in `dashboard/`
`python render.py --config config.example.toml`.

Schrift: Atkinson Hyperlegible (SIL Open Font License, siehe `dashboard/fonts/OFL.txt`).
