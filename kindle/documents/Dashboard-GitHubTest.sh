#!/bin/sh
# Name: Dashboard GitHub-Test
# Author: Kindle-Dashboard
#
# Prueft, ob der Kindle die Bilder von GitHub Pages per HTTPS laden kann.
# Veraendert nichts am System. Ergebnis: /mnt/us/dashboard/githubtest.txt

D=/mnt/us/dashboard
URL="https://manuelosburg.github.io/kindle-dashboard/tag0.png"
OUT="$D/githubtest.txt"
mkdir -p "$D"

hinweis() { command -v eips >/dev/null 2>&1 && eips 1 38 "$1                                   " >/dev/null 2>&1; }
hinweis "GitHub-Test laeuft ..."

{
    echo "GitHub-Test $(date)"
    echo "WLAN: $(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)"
    echo
    echo "\$ curl -V"
    curl -V 2>&1 | head -n 3
    echo
    echo "\$ curl $URL"
    rm -f /tmp/githubtest.png
    curl -sS -m 30 -o /tmp/githubtest.png -w "HTTP %{http_code}, %{size_download} Bytes, %{time_total} s\n" "$URL" 2>&1
    echo "curl Rueckgabe: $?"
    echo
    echo "\$ wget $URL"
    rm -f /tmp/githubtest2.png
    wget -T 30 -q -O /tmp/githubtest2.png "$URL" 2>&1
    echo "wget Rueckgabe: $? ($(wc -c </tmp/githubtest2.png 2>/dev/null) Bytes)"
} >"$OUT" 2>&1

if [ -s /tmp/githubtest.png ] && [ "$(wc -c </tmp/githubtest.png)" -gt 1000 ]; then
    hinweis "GitHub-Test: OK, Bild geladen"
else
    hinweis "GitHub-Test: FEHLER - siehe dashboard/githubtest.txt"
fi
