#!/bin/sh
# Backplane self-healing for OpenWrt based routers.
#
# Vendor firmware updates (for example GL.iNet) replace the whole system and
# drop packages installed with opkg/apk, while /etc/config survives. After such
# an update snmpd and lldpd are gone and Backplane shows the router as offline.
#
# This script puts everything back on the next boot:
#   - installs snmpd and lldpd again if they are missing (opkg or apk)
#   - restores /usr/bin/bp-ports and /usr/bin/lldp-snmp from the Backplane repo
#   - keeps the helpers and their configs in /etc/sysupgrade.conf
#   - enables and starts snmpd and lldpd
#
# Install:
#   wget -O /root/bp-fix.sh https://raw.githubusercontent.com/mb26-dev/ha-backplane/main/extras/openwrt/bp-fix.sh
#   sh /root/bp-fix.sh
# The first run adds itself to /etc/rc.local, so it runs again 60 s after every boot.

REPO="https://raw.githubusercontent.com/mb26-dev/ha-backplane/main/extras/openwrt"
SELF="/root/bp-fix.sh"
LOG="/tmp/bp-fix.log"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*"; }

if command -v apk >/dev/null 2>&1; then
    PM="apk"
elif command -v opkg >/dev/null 2>&1; then
    PM="opkg"
else
    log "no package manager found (apk/opkg), nothing to do"
    exit 0
fi

installed() {
    if [ "$PM" = "apk" ]; then
        apk info -e "$1" >/dev/null 2>&1
    else
        opkg list-installed 2>/dev/null | grep -q "^$1 "
    fi
}

install_pkg() {
    tries=0
    while [ $tries -lt 5 ]; do
        tries=$((tries + 1))
        if [ "$PM" = "apk" ]; then
            apk update >/dev/null 2>&1 && apk add "$1" && return 0
        else
            opkg update >/dev/null 2>&1 && opkg install "$1" && return 0
        fi
        log "installing $1 failed (attempt $tries), retrying in 30 s"
        sleep 30
    done
    return 1
}

fetch() {
    # $1 = file name in the repo, $2 = target path
    tmp="$2.new"
    if wget -q -O "$tmp" "$REPO/$1" || uclient-fetch -q -O "$tmp" "$REPO/$1"; then
        if [ -s "$tmp" ] && head -n 1 "$tmp" | grep -q '^#!'; then
            mv "$tmp" "$2" && chmod 755 "$2"
            return 0
        fi
    fi
    rm -f "$tmp"
    return 1
}

for pkg in snmpd lldpd; do
    if installed "$pkg"; then
        log "$pkg is installed"
    else
        log "$pkg is missing, installing"
        install_pkg "$pkg" || log "could not install $pkg"
    fi
done

# helpers are only restored when they were in use (a snmpd extend / pass entry exists)
if grep -q "/usr/bin/bp-ports" /etc/config/snmpd 2>/dev/null && [ ! -x /usr/bin/bp-ports ]; then
    fetch bp-ports /usr/bin/bp-ports && log "restored /usr/bin/bp-ports" || log "could not download bp-ports"
fi
if grep -q "/usr/bin/lldp-snmp" /etc/config/snmpd 2>/dev/null && [ ! -x /usr/bin/lldp-snmp ]; then
    fetch lldp-snmp /usr/bin/lldp-snmp && log "restored /usr/bin/lldp-snmp" || log "could not download lldp-snmp"
fi

# keep helpers and configs across sysupgrade
for f in /usr/bin/bp-ports /usr/bin/lldp-snmp "$SELF" /etc/config/snmpd /etc/config/lldpd /etc/rc.local; do
    [ -e "$f" ] || continue
    grep -qxF "$f" /etc/sysupgrade.conf 2>/dev/null || echo "$f" >> /etc/sysupgrade.conf
done

# run again after every boot
if [ -f /etc/rc.local ] && ! grep -q "bp-fix.sh" /etc/rc.local; then
    line="( sleep 60; sh $SELF >> $LOG 2>&1 ) &"
    if grep -q '^exit 0' /etc/rc.local; then
        sed -i "s|^exit 0|$line\nexit 0|" /etc/rc.local
    else
        echo "$line" >> /etc/rc.local
    fi
    log "added to /etc/rc.local"
fi

for svc in snmpd lldpd; do
    if [ -x "/etc/init.d/$svc" ]; then
        /etc/init.d/$svc enable >/dev/null 2>&1
        if ! pgrep -x "$svc" >/dev/null 2>&1; then
            /etc/init.d/$svc start >/dev/null 2>&1 && log "started $svc"
        fi
    fi
done

log "done"
