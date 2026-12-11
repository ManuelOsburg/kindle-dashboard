#!/bin/sh
# Name: Dashboard Diagnose
# Author: Kindle-Dashboard
#
# Sammelt Informationen ueber den Kindle fuer das Dashboard-Projekt und zeigt
# (falls vorhanden) /mnt/us/dashboard/test.png an. Veraendert nichts am System.
# Ergebnis: /mnt/us/dashboard/diagnose.txt (per USB im Ordner "dashboard" sichtbar)

D=/mnt/us/dashboard
mkdir -p "$D"
OUT="$D/diagnose.txt"

hinweis() {
    # Text unten auf dem Bildschirm (eips: Spalte, Zeile, Text)
    command -v eips >/dev/null 2>&1 && eips 1 38 "$1                                   " >/dev/null 2>&1
}

abschnitt() { echo; echo "===== $1"; }
lauf() { echo "\$ $*"; ( "$@" ) 2>&1 | head -n 200; }

hinweis "Diagnose laeuft ..."

{
    abschnitt "Zeit / Benutzer / System"
    lauf date
    lauf id
    lauf uname -a
    lauf cat /etc/prettyversion.txt
    lauf cat /etc/version.txt
    lauf uptime

    abschnitt "Bildschirm"
    for f in virtual_size bits_per_pixel stride rotate name; do
        echo "fb0/$f: $(cat /sys/class/graphics/fb0/$f 2>&1)"
    done
    lauf eips -i

    abschnitt "Eingabegeraete"
    lauf cat /proc/bus/input/devices
    lauf ls -l /dev/input

    abschnitt "Befehle"
    for c in eips fbink curl wget openssl lipc-get-prop lipc-set-prop lipc-wait-event \
             rtcwake hexdump od dd timeout python python3 dropbear sshd kpm busybox; do
        p=$(command -v "$c" 2>/dev/null)
        echo "$c: ${p:-FEHLT}"
    done
    echo "busybox-Applets:"
    busybox --list 2>/dev/null | tr '\n' ' '
    echo

    abschnitt "Uhr / Wecken (RTC)"
    lauf ls -l /sys/class/rtc
    for r in /sys/class/rtc/rtc*; do
        echo "$r: name=$(cat $r/name 2>&1) wakealarm=$(cat $r/wakealarm 2>&1)"
    done

    abschnitt "Strom"
    for p in status battLevel isCharging state; do
        echo "powerd $p: $(lipc-get-prop com.lab126.powerd $p 2>&1)"
    done
    lauf gasgauge-info -s

    abschnitt "WLAN / Netz"
    echo "wifid cmState: $(lipc-get-prop com.lab126.wifid cmState 2>&1)"
    lauf ifconfig wlan0
    lauf ip addr
    lauf cat /etc/resolv.conf
    echo "-- HTTP-Test (neverssl.com):"
    wget -T 10 -q -O /tmp/dash_http_test http://neverssl.com/ 2>&1 && echo "HTTP ok ($(wc -c </tmp/dash_http_test) Bytes)" || echo "HTTP fehlgeschlagen"
    echo "-- HTTPS-Test mit wget (api.brightsky.dev):"
    wget -T 10 -q -O /tmp/dash_https_test "https://api.brightsky.dev/alerts?lat=51.34&lon=12.37" 2>&1 && echo "HTTPS wget ok ($(wc -c </tmp/dash_https_test) Bytes)" || echo "HTTPS wget fehlgeschlagen"
    if command -v curl >/dev/null 2>&1; then
        lauf curl -V
        echo "-- HTTPS-Test mit curl:"
        curl -s -m 10 -o /tmp/dash_https_test2 "https://api.brightsky.dev/alerts?lat=51.34&lon=12.37" 2>&1 && echo "HTTPS curl ok ($(wc -c </tmp/dash_https_test2) Bytes)" || echo "HTTPS curl fehlgeschlagen (Code $?)"
    fi
    rm -f /tmp/dash_http_test /tmp/dash_https_test /tmp/dash_https_test2

    abschnitt "Speicher / Prozesse"
    lauf df -h /mnt/us /tmp /var/local
    lauf free
    lauf sh -c "ps | grep -E 'cvm|framework|powerd|wifid|lipc|awesome|blanket' | grep -v grep"

    abschnitt "Dienste (Upstart / init)"
    lauf initctl list
    lauf ls /etc/init
    lauf ls /etc/init.d
    lauf ls /etc/upstart
    lauf ps

    abschnitt "Dateien"
    lauf ls -la /mnt/us
    lauf ls -la /mnt/us/dashboard
} >"$OUT" 2>&1

# Anzeige-Test
if [ -f "$D/test.png" ]; then
    eips -c >/dev/null 2>&1
    if eips -f -g "$D/test.png" >>"$OUT" 2>&1; then
        echo "eips -g test.png: ok" >>"$OUT"
    else
        echo "eips -g test.png: FEHLER" >>"$OUT"
    fi
else
    echo "kein test.png gefunden" >>"$OUT"
    hinweis "Diagnose fertig: dashboard/diagnose.txt"
fi
sync
