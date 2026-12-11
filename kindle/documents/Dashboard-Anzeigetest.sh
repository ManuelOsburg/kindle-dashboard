#!/bin/sh
# Name: Dashboard Anzeigetest
# Author: Kindle-Dashboard
#
# Test: Zeigt /mnt/us/dashboard/test.png erst an, NACHDEM die Kindle-Oberflaeche
# die Bibliothek neu gezeichnet hat (das Skript laeuft dafuer im Hintergrund weiter).
# Stoppt nichts am System. Das Bild bleibt stehen, bis die Oberflaeche selbst wieder
# zeichnet (Antippen, Bildschirmschoner nach einigen Minuten).
# Protokoll: /mnt/us/dashboard/anzeigetest.txt

D=/mnt/us/dashboard
LOG="$D/anzeigetest.txt"

(
    trap '' HUP   # weiterlaufen, auch wenn der Aufrufer beendet wird
    echo "Start: $(date)"
    for warte in 3 6; do
        sleep "$warte"
        eips -c >/dev/null 2>&1
        if eips -f -g "$D/test.png" >/dev/null 2>&1; then
            echo "nach weiteren ${warte}s angezeigt: ok ($(date +%T))"
        else
            echo "nach weiteren ${warte}s: eips FEHLER"
        fi
    done
    echo "powerd: $(lipc-get-prop com.lab126.powerd status 2>&1 | head -n 2 | tr '\n' ' ')"
    sync
) >"$LOG" 2>&1 &

exit 0
