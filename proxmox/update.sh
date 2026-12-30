#!/bin/bash
# Kostki Server. Dialog layout adapted from community-scripts/core (ui/menu.func,
# ui/advanced.func and core/core.func). Independent installer, no remote sourcing.
# MIT License
# Copyright (c) 2026 Proxmox Helper Scripts (CE)
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

# Kostki console client. All downloads, verification, switching and rollback
# stay in the same oneshot service used by the dashboard and the timer.
unit=kostki-update.service
status_file=/var/lib/kostki-updates/status
version_file=/opt/kostki/current/VERSION
signers=/etc/kostki/signers
green='' yellow='' red='' reset='' spinner=''

stop_spinner() {
    if [[ -n $spinner ]]; then
        kill "$spinner" 2>/dev/null || :
        wait "$spinner" 2>/dev/null || :
        spinner=''
        printf '\r\033[2K'
    fi
}
fail() { stop_spinner; printf '  ✖️  %s%s%s\n' "$red" "$1" "$reset" >&2; exit 1; }
spin() {
    local frame
    while true; do
        for frame in ⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧ ⠇ ⠏; do
            printf '\r\033[2K%s%s Updating Kostki Server...%s' "$yellow" "$frame" "$reset"
            sleep 0.1
        done
    done
}
choose_update() {
    local choice rows cols
    if [[ ${TERM:-dumb} != dumb ]] && command -v whiptail >/dev/null &&
       read -r rows cols < <(stty size) && (( rows >= 14 && cols >= 62 )); then
        choice=$(whiptail --backtitle 'Proxmox VE Helper Scripts' \
            --title 'Kostki Server LXC Update/Setting' \
            --menu 'Support/Update functions for Kostki Server LXC. Choose an option:' 12 60 3 \
            1 'YES (Silent Mode)' 2 'YES (Verbose Mode)' 3 'NO (Cancel Update)' \
            --nocancel --default-item 1 3>&1 1>&2 2>&3) || choice=3
    else
        printf '%sUpdate Kostki Server?%s\n' "$yellow" "$reset"
        printf '  1) YES (Silent Mode)\n  2) YES (Verbose Mode)\n  3) NO (Cancel Update)\n'
        while true; do
            read -r -p 'Select option [1-3] (default: 1): ' choice || { choice=3; break; }
            choice=${choice:-1}
            [[ $choice == [123] ]] && break
        done
    fi
    case $choice in
        1) verbose=no ;;
        2) verbose=yes ;;
        *) printf '  Update cancelled.\n'; exit 0 ;;
    esac
}

run_update() {
    local before after started result rc=0 verbose=no
    before=$(<"$version_file")
    printf '  📦  Installed version: %s%s%s\n' "$green" "$before" "$reset"
    printf '  💡  A new release will save and restart a running world. Players will disconnect.\n'
    choose_update
    [[ -s $signers ]] || fail 'Missing publisher key in /etc/kostki/signers.'
    started=$(date '+%Y-%m-%d %H:%M:%S')
    if [[ $verbose == no && -n $yellow ]]; then
        spin </dev/null &
        spinner=$!
    else
        printf '  ⏳  Checking for signed Kostki Server releases...\n'
    fi
    # Blocking start waits for completion and shares a running job with the panel.
    systemctl start "$unit" || rc=$?
    stop_spinner
    if [[ $verbose == yes ]]; then
        journalctl -u "$unit" --no-pager --quiet -o cat --since "$started" || :
    fi
    (( rc == 0 )) || fail "Update failed. Check journalctl -u $unit -n 50 --no-pager"
    [[ -s $status_file && -s $version_file ]] || fail 'Missing update result or installed version.'
    after=$(<"$version_file")
    result=$(<"$status_file")
    if [[ $result == *'Świat wznowiony z zapisu.' ]]; then
        printf '  ✔️  World saved and reloaded. Players can reconnect.\n'
    fi
    if [[ $after != "$before" ]]; then
        printf '  ✔️  %sKostki Server updated from %s to %s.%s\n' "$green" "$before" "$after" "$reset"
    else
        case $result in
            *'Brak nowszego wydania.'|*"Zainstalowano $after")
                printf '  ✔️  %sKostki Server %s is up to date.%s\n' "$green" "$after" "$reset" ;;
            *'Zatrzymaj świat'*|*'Odłożono instalację.'*)
                printf '  💡  %sUpdate deferred. Save and stop the world, then run update again.%s\n' "$yellow" "$reset"
                return 3 ;;
            *) fail "Cannot confirm the update result. Check journalctl -u $unit" ;;
        esac
    fi
}
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    set -euo pipefail
    export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
    trap stop_spinner EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    [[ $# == 0 ]] || fail 'Usage: update'
    [[ $EUID == 0 ]] || fail 'Run update as root inside the Kostki Server container.'
    [[ ! -d /etc/pve && ! -e /usr/bin/pveversion && -s $version_file &&
       -x /usr/local/sbin/kostki-updater ]] || fail 'Run update inside the Kostki Server container.'
    [[ -t 0 && -t 1 ]] || fail 'Open an interactive container console to run update.'
    if [[ ${TERM:-dumb} != dumb && -z ${NO_COLOR:-} ]]; then
        green=$'\e[1;92m' yellow=$'\e[93m' red=$'\e[1;31m' reset=$'\e[m'
    fi
    run_update
fi
