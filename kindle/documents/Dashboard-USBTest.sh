#!/bin/sh
# Name: Dashboard USB-Test
# Author: kindle-dashboard
# Misst, woran der Kindle eine USB-Verbindung erkennbar macht. Laeuft ca. 3 Minuten, dann Neustart.
D=/mnt/us/dashboard
PID=/tmp/dashboard-usbtest.pid
LAUF=/tmp/usbtest-lauf.sh
# Laufendes Dashboard beenden, damit es nicht dazwischenfunkt
[ -f /tmp/dashboard.pid ] && kill -9 "$(cat /tmp/dashboard.pid)" 2>/dev/null
pkill -9 -f /tmp/dashboard-lauf.sh 2>/dev/null
pkill -9 -f "cat /dev/input/event0" 2>/dev/null
cp "$D/usbtest.sh" "$LAUF" || exit 1
rm -f "$PID"
start-stop-daemon -S -b -m -p "$PID" -a /bin/sh -- "$LAUF" >/dev/null 2>&1 \
    || nohup /bin/sh "$LAUF" >/dev/null 2>&1 &
exit 0
