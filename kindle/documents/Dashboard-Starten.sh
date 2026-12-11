#!/bin/sh
# Name: Dashboard Starten
# Author: kindle-dashboard
# Startet das Familien-Dashboard. Beenden: im Wachzustand zweimal oben tippen (Neustart).
#
# Das Skript wird nach /tmp kopiert und von dort ausgefuehrt. So stoert es den laufenden
# Ablauf nicht, wenn per USB eine neue Version von dashboard.sh aufgespielt wird.
D=/mnt/us/dashboard
START="$D/dashboard-start.txt"
PID=/tmp/dashboard.pid
LAUF=/tmp/dashboard-lauf.sh

: >"$START"
# Laeuft noch eine alte Instanz? Dann samt Kindprozessen beenden.
if [ -f "$PID" ] && kill -0 "$(cat "$PID")" 2>/dev/null; then
    echo "alte Instanz (PID $(cat "$PID")) wird beendet" >>"$START"
    kill -9 "$(cat "$PID")" 2>/dev/null
fi
pkill -9 -f "$LAUF" 2>/dev/null
pkill -9 -f "$D/dashboard.sh" 2>/dev/null
pkill -9 -f "cat /dev/input/event0" 2>/dev/null
rm -f "$PID"

if ! cp "$D/dashboard.sh" "$LAUF"; then
    echo "Kopieren nach $LAUF fehlgeschlagen" >>"$START"
    exit 1
fi
if start-stop-daemon -S -b -m -p "$PID" -a /bin/sh -- "$LAUF" >>"$START" 2>&1; then
    echo "gestartet mit start-stop-daemon" >>"$START"
else
    echo "start-stop-daemon fehlgeschlagen (Code $?), Ersatz: nohup" >>"$START"
    nohup /bin/sh "$LAUF" >/dev/null 2>&1 &
    echo "$!" >"$PID"
    echo "gestartet mit nohup, PID $!" >>"$START"
fi
exit 0
