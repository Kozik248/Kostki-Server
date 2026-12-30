#!/bin/bash
# Exercise the console client without systemd, network access or writes to /usr.
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
(
    source ./install.sh
    mkdir "$tmp/bin"
    PATH="$tmp/bin:$PATH"
    install_update_command "$tmp/bin" >"$tmp/setup"
    cmp "$tmp/bin/update" update.sh
    cmp "$tmp/bin/kostki-update" update.sh
    install_update_command "$tmp/bin" >"$tmp/setup"
    mkdir "$tmp/conflict"
    printf 'unrelated\n' >"$tmp/conflict/update"
    install_update_command "$tmp/conflict" >"$tmp/setup"
    grep -q '^unrelated$' "$tmp/conflict/update"
    cmp "$tmp/conflict/kostki-update" update.sh
    grep -q 'preserved' "$tmp/setup"
)
echo 'OK command installation and name collision'
source "$tmp/bin/kostki-update"
version_file=$tmp/VERSION status_file=$tmp/status signers=$tmp/signers
printf 'test' >"$signers"
systemctl() {
    [[ $* == 'start kostki-update.service' ]] || return 42
    echo "$*" >>"$tmp/calls"
    case $scenario in
        restored) echo 1.2.0 >"$version_file"; msg='Zainstalowano 1.2.0. Świat wznowiony z zapisu.' ;;
        upgrade) echo 1.1.3 >"$version_file"; msg='Zainstalowano 1.1.3' ;;
        current) msg='Brak nowszego wydania.' ;;
        busy) msg='Dostępna wersja 1.1.3. Zatrzymaj świat i ponów lub poczekaj na następny termin.' ;;
        race) msg='Świat jest uruchomiony. Odłożono instalację.' ;;
        fail) return 1 ;;
        *) return 42 ;;
    esac
    echo "2026-01-01 10:00  $msg" >"$status_file"
}
journalctl() { echo "service log: $*"; }
stty() { echo '24 80'; }
whiptail() {
    printf '%s\n' "$*" >"$tmp/menu"
    if [[ $choice_id == ESC ]]; then return 255; fi
    printf '%s' "$choice_id" >&2
}
check() {
    local scenario=$1 choice_id=$2 expected=$3 pattern=$4 rc=0
    echo 1.1.2 >"$version_file"
    : >"$tmp/calls"
    # Preserve errexit inside the client, even when testing nonzero results.
    set +e
    (set -e; run_update) <<<"$choice_id" >"$tmp/result" 2>&1
    rc=$?
    set -e
    if [[ $rc != "$expected" ]] || ! grep -Fq "$pattern" "$tmp/result"; then
        cat "$tmp/result"; echo "Failed: $scenario ($rc)"; exit 1
    fi
    if [[ $scenario == cancel || $scenario == missing ]]; then
        [[ ! -s $tmp/calls ]]
    else
        [[ $(wc -l <"$tmp/calls") == 1 ]]
    fi
    echo "OK $scenario ($choice_id)"
}
TERM=xterm
check upgrade 1 0 'from 1.1.2 to 1.1.3'
grep -q '12 60 3 1 YES (Silent Mode) 2 YES (Verbose Mode) 3 NO (Cancel Update)' "$tmp/menu"
if grep -q 'service log' "$tmp/result"; then exit 1; fi
check restored 1 0 'World saved and reloaded'
check current 2 0 'is up to date'
grep -q 'service log: -u kostki-update.service' "$tmp/result"
check busy 1 3 'Update deferred'
check race 1 3 'Update deferred'
check fail 1 1 'Update failed'
check cancel 3 0 'cancelled'
check cancel ESC 0 'cancelled'
TERM=dumb
check current '' 0 'is up to date'
check upgrade 2 0 'service log'
check cancel 3 0 'cancelled'
: >"$signers"
check missing 1 1 'Missing publisher key'
