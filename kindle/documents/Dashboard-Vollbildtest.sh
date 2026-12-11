#!/bin/sh
# Name: Dashboard Vollbildtest
# Author: Kindle-Dashboard
#
# Startet /mnt/us/dashboard/vollbildtest.sh als eigenstaendigen Hintergrundprozess,
# damit er das Pausieren der Kindle-Oberflaeche uebersteht.
# Pausiert die Oberflaeche fuer 60 Sekunden und stellt sie danach wieder her.

D=/mnt/us/dashboard
START="$D/vollbildtest-start.txt"
PID=/tmp/dashboard-vollbildtest.pid
rm -f "$PID"

# Weg 1: start-stop-daemon mit eigener PID-Datei (eigene Sitzung)
if start-stop-daemon -S -b -m -p "$PID" -a /bin/sh -- "$D/vollbildtest.sh" >"$START" 2>&1; then
    echo "gestartet mit start-stop-daemon" >>"$START"
else
    echo "start-stop-daemon fehlgeschlagen (Code $?), Ersatz: nohup" >>"$START"
    # Weg 2: nohup im Hintergrund (das Arbeitsskript ignoriert HUP/INT/TERM selbst)
    nohup /bin/sh "$D/vollbildtest.sh" >/dev/null 2>&1 &
    echo "gestartet mit nohup, PID $!" >>"$START"
fi
exit 0
