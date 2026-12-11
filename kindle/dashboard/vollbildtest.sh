#!/bin/sh
# Arbeitsskript fuer den Vollbild-/Touchtest (wird von "Dashboard Vollbildtest" gestartet).
# 1. Kindle-Oberflaeche (framework = Bibliothek, pillow = Statusleiste/Uhr) pausieren
# 2. Anleitungsbild zeigen, 60 s lang Touch-Ereignisse aufzeichnen
# 3. Infos zu SSH sammeln
# 4. Oberflaeche wieder starten; falls das scheitert: Neustart

trap '' HUP INT TERM
D=/mnt/us/dashboard
exec >"$D/vollbildtest.txt" 2>&1

echo "Start: $(date)"
echo "--- vorher"
initctl status framework
initctl status pillow
ps | grep -v grep | grep -iE "sh_integration|scriptlet|vollbild"

lipc-set-prop com.lab126.powerd preventScreenSaver 1
echo "preventScreenSaver 1: $?"
sleep 3

stop framework; echo "stop framework: $?"
stop pillow;    echo "stop pillow: $?"
sleep 2
initctl status framework
initctl status pillow

eips -c >/dev/null 2>&1
eips -f -g "$D/touchtest.png"; echo "eips touchtest.png: $?"

cat /dev/input/event1 >"$D/touch.bin" &
CATPID=$!
sleep 60
kill "$CATPID" 2>/dev/null
echo "touch.bin: $(wc -c <"$D/touch.bin") Bytes"

echo "--- Netzwerk-Ports"
netstat -tln
echo "--- /etc/init/sshd.conf"
head -n 60 /etc/init/sshd.conf
echo "--- /etc/init/usbnet-autostart.conf"
head -n 60 /etc/init/usbnet-autostart.conf
echo "--- /mnt/us/usbnet"
ls -la /mnt/us/usbnet 2>&1 | head -n 30
echo "--- /etc/init/framework.conf"
head -n 80 /etc/init/framework.conf

echo "--- wiederherstellen"
eips -c >/dev/null 2>&1
start pillow;    echo "start pillow: $?"
start framework; echo "start framework: $?"
lipc-set-prop com.lab126.powerd preventScreenSaver 0
echo "preventScreenSaver 0: $?"
sleep 45
initctl status framework
initctl status pillow
if ! initctl status framework | grep -q "start/running"; then
    echo "framework nicht zurueck -> Neustart"
    sync
    reboot
fi
echo "Ende: $(date)"
sync
