#!/bin/sh
# Arbeitsskript fuer den Schlaftest (gestartet von "Dashboard Schlaftest").
# 3 Runden: Wecker in 120 s stellen, Tiefschlaf (suspend to RAM), nach dem Aufwachen
# Dauer, Wecker-Status, WLAN und HTTPS pruefen. Am Ende Neustart (sicherer Normalzustand).

trap '' HUP INT TERM
D=/mnt/us/dashboard
exec >"$D/schlaftest.txt" 2>&1

log() { echo "$(date +%T) $*"; sync; }
status() { eips 1 "$1" "$2                                        " >/dev/null 2>&1; }
wecker_info() {
    for r in rtc0 rtc1; do
        echo "   $r: since_epoch=$(cat /sys/class/rtc/$r/since_epoch 2>&1) wakealarm=$(cat /sys/class/rtc/$r/wakealarm 2>&1)"
    done
}

log "Start"
echo "/sys/power/state: $(cat /sys/power/state 2>&1)"
ls /sys/power
for f in wake_lock wake_unlock wakeup_count autosleep; do
    [ -e /sys/power/$f ] && echo "/sys/power/$f: $(cat /sys/power/$f 2>&1)"
done
wecker_info
echo "powerd: $(lipc-get-prop com.lab126.powerd state 2>&1)"

lipc-set-prop com.lab126.powerd preventScreenSaver 1; echo "preventScreenSaver 1: $?"
sleep 3
stop framework; echo "stop framework: $?"
stop pillow;    echo "stop pillow: $?"
sleep 2
eips -c >/dev/null 2>&1
eips -f -g "$D/schlaftest.png" >/dev/null 2>&1; echo "eips schlaftest.png: $?"

# Tastenereignisse (Ein/Aus-Taste) waehrend des ganzen Tests mitschreiben
cat /dev/input/event0 >"$D/taste.bin" &
CATPID=$!

for runde in 1 2 3; do
    echo
    log "=== Runde $runde"
    for r in rtc0 rtc1; do
        echo 0 >/sys/class/rtc/$r/wakealarm 2>/dev/null
        jetzt=$(cat /sys/class/rtc/$r/since_epoch 2>/dev/null)
        if [ -n "$jetzt" ]; then
            echo $((jetzt + 120)) >/sys/class/rtc/$r/wakealarm 2>&1 || echo "   $r: Wecker setzen fehlgeschlagen"
        fi
    done
    echo "   Wecker gestellt:"; wecker_info
    T0=$(date +%s)
    status $runde "Runde $runde: schlaeft seit $(date +%H:%M:%S) ..."
    sleep 2
    sync
    echo mem >/sys/power/state
    rc=$?
    T1=$(date +%s)
    dauer=$((T1 - T0))
    log "aufgewacht nach ${dauer} s (echo mem rc=$rc)"
    echo "   Wecker danach:"; wecker_info
    echo "   powerd: $(lipc-get-prop com.lab126.powerd state 2>&1)"
    echo "   taste.bin bisher: $(wc -c <"$D/taste.bin") Bytes"

    # WLAN nach dem Aufwachen
    w=0; ws=""
    while [ $w -lt 60 ]; do
        ws=$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)
        [ "$ws" = "CONNECTED" ] && break
        sleep 1; w=$((w + 1))
    done
    log "WLAN: $ws nach ${w} s"
    if curl -s -m 15 -o /dev/null "https://api.brightsky.dev/alerts?lat=51.34&lon=12.37"; then net="HTTPS ok"; else net="HTTPS FEHLER"; fi
    log "$net"
    status $runde "Runde $runde: wach nach ${dauer}s, WLAN ${w}s, $net"
    sleep 15
done

kill "$CATPID" 2>/dev/null
echo
log "taste.bin: $(wc -c <"$D/taste.bin") Bytes"
for r in rtc0 rtc1; do echo 0 >/sys/class/rtc/$r/wakealarm 2>/dev/null; done
status 4 "Test fertig - Neustart in 10 s"
log "Neustart"
sync
sleep 10
reboot
