#!/bin/sh
# Name: Dashboard Schlaftest
# Author: Kindle-Dashboard
#
# Startet /mnt/us/dashboard/schlaftest.sh als eigenstaendigen Hintergrundprozess.
# Test: 3x Tiefschlaf mit Wecker; am Ende startet der Kindle neu.

D=/mnt/us/dashboard
START="$D/schlaftest-start.txt"
PID=/tmp/dashboard-schlaftest.pid
rm -f "$PID"

if start-stop-daemon -S -b -m -p "$PID" -a /bin/sh -- "$D/schlaftest.sh" >"$START" 2>&1; then
    echo "gestartet mit start-stop-daemon" >>"$START"
else
    echo "start-stop-daemon fehlgeschlagen (Code $?), Ersatz: nohup" >>"$START"
    nohup /bin/sh "$D/schlaftest.sh" >/dev/null 2>&1 &
    echo "gestartet mit nohup, PID $!" >>"$START"
fi
exit 0
