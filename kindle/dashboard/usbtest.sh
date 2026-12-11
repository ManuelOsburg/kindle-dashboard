#!/bin/sh
# USB-Test: Woran erkennt man eine USB-Verbindung, wenn framework/pillow angehalten sind?
# Protokolliert alle 2 s Stromversorgung, USB-Controller und Einhaengezustand von /mnt/us.
# Waehrend des Tests wird NUR nach /tmp (RAM) geschrieben; erst nach dem Abziehen wird das
# Ergebnis nach /mnt/us/dashboard/usbtest.txt kopiert. Danach Neustart.

trap '' HUP INT TERM
T=/tmp/usbtest.txt
ZIEL=/mnt/us/dashboard/usbtest.txt
: >"$T"
log() { echo "$(date '+%H:%M:%S') $*" >>"$T"; }
zeile() { eips 1 "$1" "$2                                        " >/dev/null 2>&1; }

lipc-set-prop com.lab126.powerd preventScreenSaver 1 2>/dev/null
stop framework >/dev/null 2>&1
stop pillow >/dev/null 2>&1
sleep 1
eips -c >/dev/null 2>&1
zeile 2 "USB-Test (ca. 3 Minuten)"
zeile 4 "Kabel NICHT eingesteckt lassen."
zeile 5 "Bitte den Anweisungen unten folgen."

log "=== Einmalige Bestandsaufnahme"
for d in /sys/class/power_supply/*; do
    [ -d "$d" ] || continue
    log "power_supply $(basename "$d"):"
    for f in "$d"/*; do
        [ -f "$f" ] && [ -r "$f" ] && log "   $(basename "$f") = $(head -c 80 "$f" 2>/dev/null | tr '\n' ' ')"
    done
done
ls -la /sys/class/udc/ >>"$T" 2>&1
for f in /sys/class/udc/*/state /sys/class/udc/*/current_speed; do
    [ -f "$f" ] && log "$f = $(cat "$f" 2>/dev/null)"
done
log "lsmod:"; lsmod >>"$T" 2>&1
log "lipc-probe volumd:"; lipc-probe -v com.lab126.volumd >>"$T" 2>&1
log "lipc-probe powerd (Auszug):"; lipc-probe -v com.lab126.powerd 2>&1 | head -60 >>"$T"
log "mount:"; mount >>"$T" 2>&1

messen() {
    m=nein; mountpoint -q /mnt/us && m=ja
    s=""
    for d in /sys/class/power_supply/*; do
        [ -f "$d/online" ] && s="$s $(basename "$d").online=$(cat "$d/online" 2>/dev/null)"
        [ -f "$d/status" ] && s="$s $(basename "$d").status=$(cat "$d/status" 2>/dev/null)"
    done
    u=""
    for f in /sys/class/udc/*/state; do [ -f "$f" ] && u="$u udc=$(cat "$f" 2>/dev/null)"; done
    c=$(lipc-get-prop com.lab126.powerd isCharging 2>/dev/null)
    log "$1 | mnt_us=$m isCharging=$c$s$u"
}

log "=== Messung alle 2 s"
i=0
while [ $i -lt 80 ]; do
    case $i in
        5)  zeile 7 ">>> JETZT USB-Kabel zum PC einstecken <<<"; log "--- Anweisung: einstecken" ;;
        40) zeile 7 ">>> JETZT USB-Kabel abziehen <<<            "; log "--- Anweisung: abziehen" ;;
    esac
    messen "$i"
    sleep 2
    i=$((i + 1))
done

zeile 7 "Messung fertig. Kabel bitte abgezogen lassen.  "
# Erst kopieren, wenn /mnt/us eingehaengt ist (hoechstens 5 min warten)
i=0
while ! mountpoint -q /mnt/us && [ $i -lt 150 ]; do sleep 2; i=$((i + 1)); done
sleep 3
cp "$T" "$ZIEL" && sync
zeile 9 "Ergebnis gespeichert. Kindle startet neu..."
sleep 5
reboot
