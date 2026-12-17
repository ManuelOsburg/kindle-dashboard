#!/bin/sh
# Kindle-Dashboard im Akkubetrieb (Kindle Paperwhite 2, Firmware 5.12.2.2).
#
# Ablauf:
#   - Kindle-Oberflaeche (framework, pillow) anhalten, damit nichts uebermalt.
#   - Jede Stunde (Minute MINUTE) per RTC-Wecker aufwachen, Bilder holen, anzeigen, schlafen.
#   - Ein/Aus-Taste weckt: WACH Sekunden lang blaettern.
#       rechte Haelfte tippen / nach links wischen  -> naechster Tag
#       linke Haelfte tippen  / nach rechts wischen -> vorheriger Tag
#       Ein/Aus-Taste                               -> sofort wieder schlafen
#       oberer Rand zweimal tippen                  -> Dashboard beenden (Neustart)
#   - USB-Kabel eingesteckt (PC oder Netzteil)      -> Dashboard beenden (Neustart), ohne vorher
#     noch etwas auf den Kindle-Speicher zu schreiben. Grund: Bei angehaltener Oberflaeche bleibt
#     /mnt/us eingehaengt, waehrend der PC das Laufwerk ebenfalls sieht (gemessen 2026-12-11).
#
# Gestartet wird es von /mnt/us/documents/Dashboard-Starten.sh.
# Einstellungen: /mnt/us/dashboard/dashboard.conf

D=/mnt/us/dashboard
LOG=$D/dashboard.log
BILD=/tmp/dashboard-bilder
TASTE=/tmp/dashboard-taste
RTCS="/sys/class/rtc/rtc0 /sys/class/rtc/rtc1"
BEENDET=0

# Voreinstellungen (dashboard.conf ueberschreibt sie)
SERVER=""      # z. B. http://192.168.178.50:8080  - leer: Bilder aus $D/bilder
SEITEN=4       # Anzahl der Tagesseiten tag0.png ... tag3.png
WACH=120       # Sekunden wach nach Druck auf die Ein/Aus-Taste (jede Beruehrung verlaengert)
MINUTE=5       # Weckzeit: so viele Minuten nach jeder vollen Stunde
AKKU_WARNUNG=15
LICHT=0        # Frontlicht-Stufe (powerd flIntensity) beim stuendlichen Aufwachen; "" = nicht anfassen
ALT_STUNDEN=3  # Hinweis, wenn das Bild auf dem Server aelter ist (GitHub erneuert nicht)
RUHE_VON=23    # Nachtruhe (Ortszeit): von RUHE_VON bis RUHE_BIS Uhr nicht aufwachen (Akku);
RUHE_BIS=6     #   die Nachtseite bleibt so lange stehen. RUHE_VON="" schaltet das ab.
# Ortszeit fuer die Nachtruhe (POSIX-Angabe, braucht keine Zeitzonen-Dateien): Mitteleuropa
ZONE="CET-1CEST,M3.5.0,M10.5.0/3"

# Steckt ein USB-Kabel? Gemessen: powerd isCharging springt 0 -> 1, der Akkustatus wechselt
# von "Discharging" auf "Charging"/"Full".
kabel() {
    [ "$(lipc-get-prop com.lab126.powerd isCharging 2>/dev/null)" = 1 ] && return 0
    case "$(cat /sys/class/power_supply/max77696-battery/status 2>/dev/null)" in
        Charging|Full) return 0 ;;
    esac
    return 1
}

# Schreibt nie, solange ein Kabel steckt (der PC koennte gleichzeitig auf den Speicher zugreifen)
log() { kabel || echo "$(date '+%d.%m. %H:%M:%S') $*" >>"$LOG"; }

# Frontlicht: Die beim Start eingestellte Stufe (LICHT_ALT) gilt, wenn man den Kindle per
# Taste weckt. Vor dem Schlafen auf LICHT (0), damit es beim stuendlichen Aufwachen aus bleibt.
# Vor jedem Neustart zurueck auf LICHT_ALT (powerd merkt sich die Stufe).
LICHT_ALT=""
licht_merken() { LICHT_ALT=$(lipc-get-prop com.lab126.powerd flIntensity 2>/dev/null); }
licht_dunkel() {
    [ -n "$LICHT" ] && [ -n "$LICHT_ALT" ] || return 0   # ohne gemerkte Stufe nichts aendern
    lipc-set-prop com.lab126.powerd flIntensity "$LICHT" 2>/dev/null
    return 0
}
licht_zurueck() {
    [ -n "$LICHT_ALT" ] && lipc-set-prop com.lab126.powerd flIntensity "$LICHT_ALT" 2>/dev/null
    return 0
}
# fuer das Log (Pruefung, ob das Licht wirklich aus ist)
licht_info() {
    lb=""
    for lf in /sys/class/backlight/*/brightness; do
        [ -r "$lf" ] || continue
        ln=${lf%/brightness}
        lb="$lb ${ln##*/}=$(cat "$lf" 2>/dev/null)"
    done
    echo "Licht $(lipc-get-prop com.lab126.powerd flIntensity 2>/dev/null), raw $(lipc-get-prop com.lab126.powerd flRawIntensity 2>/dev/null)$lb"
}

kabel_ende() {
    BEENDET=1
    licht_zurueck
    wecker_aus
    eips -c >/dev/null 2>&1
    eips 2 10 "USB-Kabel erkannt - Dashboard beendet" >/dev/null 2>&1
    eips 2 12 "Kindle startet neu" >/dev/null 2>&1
    sleep 3
    reboot
    exit 0
}

trap '' HUP INT TERM
trap 'abbruch' EXIT

abbruch() {
    [ "$BEENDET" = 1 ] && return
    log "Skript unerwartet beendet - Neustart"   # log schreibt nicht, wenn ein Kabel steckt
    licht_zurueck
    wecker_aus
    sync
    reboot
}

beenden() {
    BEENDET=1
    log "Beenden per Geste - Neustart"
    licht_zurueck
    wecker_aus
    eips -c >/dev/null 2>&1
    eips 2 10 "Dashboard beendet - Kindle startet neu" >/dev/null 2>&1
    sync
    sleep 2
    reboot
    exit 0
}

einstellungen() {
    if [ -f "$D/dashboard.conf" ]; then
        # Windows-Zeilenenden entfernen, falls die Datei mit dem Editor bearbeitet wurde
        sed 's/\r$//' "$D/dashboard.conf" >/tmp/dashboard.conf && . /tmp/dashboard.conf
    fi
    SERVER=${SERVER%/}
}

zeige() {
    if [ -s "$1" ]; then
        eips -f -g "$1" >/dev/null 2>&1 || log "eips $1 fehlgeschlagen"
    else
        log "Bild fehlt: $1"
    fi
}

# Hinweiszeile oben (eips-Textzeile 0); ueberdeckt einen Teil des Bildes
hinweis() { eips 1 0 "$1" >/dev/null 2>&1; }

akku() {
    a=$(gasgauge-info -s 2>/dev/null)
    [ -n "$a" ] || a=$(lipc-get-prop com.lab126.powerd battLevel 2>/dev/null)
    echo "${a%%%*}"
}

wecker_aus() { for r in $RTCS; do echo 0 >"$r/wakealarm" 2>/dev/null; done; }

# --- Bilder holen -----------------------------------------------------------------
QUELLE=$D/bilder
HOLFEHLER=0
HOLNEU=0       # Anzahl der beim letzten Abruf neu geholten Bilder
LETZT_OK=""    # Uhrzeit des letzten erfolgreichen Abrufs (nur im Speicher)
BILD_ALT=""    # Alter des Serverbildes beim letzten Abruf in Stunden

holen() {
    if [ -z "$SERVER" ]; then
        QUELLE=$D/bilder
        return
    fi
    QUELLE=$BILD
    mkdir -p "$BILD"
    i=0
    ws=""
    while [ $i -lt 60 ]; do
        ws=$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)
        [ "$ws" = CONNECTED ] && break
        sleep 1
        i=$((i + 1))
    done
    [ "$ws" = CONNECTED ] || log "WLAN nicht verbunden: cmState=${ws:-?}, wirelessEnable=$(lipc-get-prop com.lab126.cmd wirelessEnable 2>&1)"
    fehler=0
    n=0
    netz=0      # 1, sobald ein Abruf geklappt hat
    meldung=""
    for f in aktuell $(i=0; while [ $i -lt "$SEITEN" ]; do echo tag$i; i=$((i + 1)); done); do
        # "WLAN verbunden" heisst noch nicht, dass Namensaufloesung/HTTPS schon gehen
        # (im Schlaftest erst nach 3-4 s): bis zum ersten Erfolg mehrfach versuchen
        versuch=0
        while :; do
            # -R: Dateizeit = Last-Modified des Servers (fuer den Hinweis "Bild veraltet")
            err=$(curl -fsSR -m 15 -o "$BILD/$f.neu" "$SERVER/$f.png" 2>&1)
            code=$?
            [ $code -eq 0 ] && [ "$(wc -c <"$BILD/$f.neu" 2>/dev/null)" -gt 1000 ] && break
            versuch=$((versuch + 1))
            [ $netz -eq 1 ] && [ $versuch -ge 2 ] && break
            [ $versuch -ge 6 ] && break
            sleep 4
        done
        if [ $code -eq 0 ] && [ "$(wc -c <"$BILD/$f.neu" 2>/dev/null)" -gt 1000 ]; then
            mv "$BILD/$f.neu" "$BILD/$f.png"
            n=$((n + 1))
            netz=1
        else
            rm -f "$BILD/$f.neu"
            fehler=$((fehler + 1))
            meldung="$f: curl $code ${err}"
            # schon das erste Bild ging nicht: kein Netz, Rest nicht versuchen (Akku)
            [ $netz -eq 0 ] && { fehler=$((fehler + SEITEN)); break; }
        fi
    done
    HOLFEHLER=$fehler
    HOLNEU=$n
    if [ $n -gt 0 ]; then
        LETZT_OK=$(date '+%H:%M')
        # beim Abruf messen (nicht beim Anzeigen: nachts liegt der letzte Abruf Stunden zurueck)
        BILD_ALT=$(bild_alter "$BILD/aktuell.png")
    fi
    log "geholt: $n Bilder, $fehler Fehler (WLAN $ws nach $i s)${meldung:+ - $meldung}"
}

# Alter eines Bildes in Stunden laut Dateizeit (curl -R: Last-Modified des Servers);
# leer, wenn die Dateizeit nicht lesbar ist
bild_alter() {
    m=$(date -r "$1" +%s 2>/dev/null || stat -c %Y "$1" 2>/dev/null)
    [ -n "$m" ] || return
    echo $(( ($(date +%s) - m) / 3600 ))
}

anzeigen_regulaer() {
    zeige "$QUELLE/aktuell.png"
    a=$(akku)
    text=""
    if [ "$HOLFEHLER" -gt 0 ] && [ ! -s "$QUELLE/aktuell.png" ]; then
        text="Keine Verbindung zum Server"
    elif [ "$HOLFEHLER" -gt 0 ] && [ "$HOLNEU" -eq 0 ]; then
        # nichts Neues geholt (fehlt nur eine Blaetterseite, ist aktuell.png trotzdem frisch)
        if [ -n "$LETZT_OK" ]; then text="Keine neuen Daten seit $LETZT_OK"
        else text="Server nicht erreichbar - altes Bild"; fi
    elif [ -n "$SERVER" ] && [ -n "$BILD_ALT" ] && [ "$BILD_ALT" -ge "$ALT_STUNDEN" ]; then
        text="Bild vom Server ist $BILD_ALT Stunden alt"
    fi
    if [ -n "$a" ] && [ "$a" -le "$AKKU_WARNUNG" ] 2>/dev/null; then
        if [ -n "$text" ]; then text="$text - Akku $a %"; else text="Akku $a % - bitte laden"; fi
    fi
    [ -n "$text" ] && hinweis "$text"
}

# Verschiebt eine Weckzeit (Epoch) aus der Nachtruhe heraus auf RUHE_BIS:MINUTE Ortszeit.
# Kann date die Zeit nicht umrechnen, bleibt die Weckzeit unveraendert (stuendlich wie bisher).
nachtruhe() {
    z=$1
    [ -n "$RUHE_VON" ] || { echo "$z"; return; }
    k=0
    while [ $k -lt 12 ]; do
        h=$(TZ="$ZONE" date -d "@$z" +%H 2>/dev/null)
        case "$h" in [0-2][0-9]) ;; *) echo "$1"; return ;; esac
        h=${h#0}
        if [ "$RUHE_VON" -gt "$RUHE_BIS" ]; then
            { [ "$h" -ge "$RUHE_VON" ] || [ "$h" -lt "$RUHE_BIS" ]; } || break
        else
            { [ "$h" -ge "$RUHE_VON" ] && [ "$h" -lt "$RUHE_BIS" ]; } || break
        fi
        z=$((z + 3600))
        k=$((k + 1))
    done
    echo "$z"
}

# --- Schlafen -----------------------------------------------------------------------
# Rueckgabe in WECKGRUND: timer, taste oder fehler
schlafen() {
    jetzt=$(cat /sys/class/rtc/rtc0/since_epoch)
    ziel=$(( jetzt / 3600 * 3600 + MINUTE * 60 ))
    while [ "$ziel" -le $((jetzt + 60)) ]; do ziel=$((ziel + 3600)); done
    ziel=$(nachtruhe "$ziel")
    for r in $RTCS; do
        echo 0 >"$r/wakealarm"
        echo "$ziel" >"$r/wakealarm"
    done
    log "schlafe bis $(date -d "@$ziel" '+%H:%M' 2>/dev/null || echo "$ziel"), Akku $(akku) %"
    licht_dunkel
    sync
    t0=$(date +%s)
    echo mem >/sys/power/state
    rc=$?
    kabel && kabel_ende          # vor jedem Schreiben pruefen (das Einstecken kann wecken)
    dauer=$(( $(date +%s) - t0 ))
    if [ -n "$(cat /sys/class/rtc/rtc0/wakealarm 2>/dev/null)" ]; then
        WECKGRUND=taste
        [ $rc -ne 0 ] && WECKGRUND=fehler
    else
        WECKGRUND=timer
    fi
    wecker_aus
    log "aufgewacht nach $dauer s: $WECKGRUND (rc=$rc), $(licht_info)"
    if [ "$WECKGRUND" = fehler ] && [ "$dauer" -lt 5 ]; then
        # Schlafen ging nicht (z. B. USB angeschlossen) - kurz warten statt im Kreis zu laufen
        sleep 60
    fi
}

# --- Blaettern ----------------------------------------------------------------------
# Hinweis: Das Skript ignoriert TERM (trap oben); das erben gestartete Programme.
# Deshalb mit KILL beenden, sonst wartet dd ewig auf eine Beruehrung.
if timeout -s KILL -t 1 true 2>/dev/null; then TO="timeout -s KILL -t"; else TO="timeout -s KILL"; fi

if [ "$(printf 'AB' | od -An -tu2 2>/dev/null | tr -d ' ')" = 16961 ]; then
    dekodieren() { od -An -v -tu2; }
else
    dekodieren() { hexdump -v -e '8/2 "%u " "\n"'; }
fi

# Liest Touch-Ereignisse (je 16 Byte: sec, usec, type, code, value) und gibt pro
# beendeter Beruehrung "x0,y0,x1,y1" aus (Start- und Endpunkt).
beruehrungen() {
    $TO 1 dd bs=1024 count=1 <&3 2>/dev/null | dekodieren | awk -v st="$TSTATE" '
        BEGIN { n = split(st, s, ","); x0 = s[1]; y0 = s[2]; x1 = s[3]; y1 = s[4]; neu = s[5] }
        {
            typ = $5; code = $6; wert = $7 + 65536 * $8
            if (typ == 1 && code == 330 && wert == 1) { neu = 1 }
            else if (typ == 3 && code == 53) { if (neu) x0 = wert; x1 = wert }
            else if (typ == 3 && code == 54) { if (neu) y0 = wert; y1 = wert }
            else if (typ == 0 && code == 0) { if (neu && x0 != "" && y0 != "") neu = 0 }
            if (typ == 1 && code == 330 && wert == 0) { print "T:" x0 "," y0 "," x1 "," y1; x0 = ""; y0 = "" }
        }
        END { print "S:" x0 "," y0 "," x1 "," y1 "," neu }'
}

taste_gedrueckt() {
    [ -s "$TASTE" ] || return 1
    dekodieren <"$TASTE" | awk '$5 == 1 && $6 == 116 && $7 == 1 { f = 1 } END { exit !f }'
}

blaettern() {
    exec 3</dev/input/event1
    : >"$TASTE"
    cat /dev/input/event0 >"$TASTE" 2>/dev/null &
    TPID=$!
    p=-1           # -1 = aktuell.png, sonst tag$p.png
    oben=0
    TSTATE=",,,,0"
    ende=$(( $(date +%s) + WACH ))
    runden=0
    tipps=0
    log "blaettern (bis $(date -d "@$ende" '+%H:%M:%S' 2>/dev/null || echo "$ende"))"
    while [ "$(date +%s)" -lt "$ende" ]; do
        runden=$((runden + 1))
        kabel && kabel_ende
        if taste_gedrueckt; then
            log "Ein/Aus-Taste - zurueck in den Schlaf"
            # Nach jedem Tastendruck stellt ein anderer Dienst (vermutlich powerd) die
            # Status-Lampe um (Log 12.12.: max77696-leds.0 manual_mode 0->1, flash_param
            # 15,0,0 -> 0,15,0 innerhalb von 3 s). Ohne Warten ging das Geraet mitten darin
            # schlafen und die gruene Lampe leuchtete minutenlang; mit 3 s Warten trat das
            # am 12./13.12. nicht mehr auf.
            sleep 3
            break
        fi
        for e in $(beruehrungen); do
            case "$e" in
                S:*) TSTATE=${e#S:}; continue ;;
                T:*) ;;
                *) continue ;;
            esac
            set -- $(echo "${e#T:}" | tr ',' ' ')
            [ $# -eq 4 ] || continue
            x0=$1; y0=$2; x1=$3
            dx=$((x1 - x0))
            tipps=$((tipps + 1))
            ende=$(( $(date +%s) + WACH ))
            if [ "$dx" -le -150 ]; then richtung=1
            elif [ "$dx" -ge 150 ]; then richtung=-1
            elif [ "$y0" -lt 110 ]; then
                if [ "$oben" = 1 ]; then beenden; fi
                oben=1
                hinweis "Dashboard beenden? Nochmal oben tippen."
                continue
            elif [ "$x0" -lt 379 ]; then richtung=-1
            else richtung=1
            fi
            if [ "$oben" = 1 ]; then
                oben=0
                [ $p -lt 0 ] && zeige "$QUELLE/aktuell.png" || zeige "$QUELLE/tag$p.png"
                continue
            fi
            if [ $p -lt 0 ]; then
                [ $richtung -gt 0 ] && q=1 || q=0
            else
                q=$((p + richtung))
            fi
            [ $q -lt 0 ] && q=0
            [ $q -ge "$SEITEN" ] && q=$((SEITEN - 1))
            if [ $q -ne $p ] && [ -s "$QUELLE/tag$q.png" ]; then
                p=$q
                zeige "$QUELLE/tag$p.png"
            fi
        done
    done
    kill -9 $TPID 2>/dev/null
    exec 3<&-
    log "blaettern beendet: $runden Durchlaeufe, $tipps Beruehrungen, Seite $p"
    # zurueck zum aktuellen Bild, mit Hinweiszeile (Akku, Verbindung)
    [ $p -ge 0 ] || [ "$oben" = 1 ] && anzeigen_regulaer
    return 0
}

# --- Hauptprogramm ------------------------------------------------------------------
if kabel; then
    # Oberflaeche laeuft noch: nur kurz Hinweis, nichts anhalten, nichts schreiben
    BEENDET=1
    eips 2 10 "Dashboard: bitte erst das USB-Kabel abziehen" >/dev/null 2>&1
    exit 0
fi
[ -f "$LOG" ] && [ "$(wc -c <"$LOG")" -gt 200000 ] && mv "$LOG" "$LOG.alt"
einstellungen
log "=== Start (Server: ${SERVER:-keiner, Bilder aus $D/bilder}, timeout: $TO)"

lipc-set-prop com.lab126.powerd preventScreenSaver 1 2>/dev/null
# Erst holen, solange die Oberflaeche (framework) noch laeuft: beim ersten Test mit GitHub
# war das WLAN nach "stop framework" 30 s lang nicht verbunden (Ursache ungeklaert)
eips 2 38 "Dashboard: hole Bilder ..." >/dev/null 2>&1
holen
log "vorher: $(licht_info)"
licht_merken
stop framework >/dev/null 2>&1
stop pillow >/dev/null 2>&1
sleep 1

anzeigen_regulaer
blaettern            # direkt nach dem Start kann man gleich blaettern

while :; do
    kabel && kabel_ende
    schlafen
    case "$WECKGRUND" in
        timer)
            einstellungen
            holen
            anzeigen_regulaer
            ;;
        taste)
            licht_zurueck            # wer den Kindle weckt, bekommt sein gewohntes Licht
            blaettern
            # Ist die Weckzeit waehrend des Blaetterns verstrichen (oder weniger als 60 s entfernt:
            # schlafen() wuerde sie dann auf die naechste Stunde schieben), jetzt aktualisieren
            if [ $(( $(cat /sys/class/rtc/rtc0/since_epoch) + 60 )) -ge "$ziel" ]; then
                einstellungen
                holen
                anzeigen_regulaer
            fi
            ;;
        *)
            ;;
    esac
done
