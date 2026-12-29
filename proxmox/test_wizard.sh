#!/bin/bash
# Run with bash proxmox/test_wizard.sh. No host or container changes.
set -Eeuo pipefail
shopt -s inherit_errexit
cd "$(dirname "$0")"
source ./install.sh
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
KOSTKI_PAYLOAD=$PWD/install.sh
if [[ $(uname -s) == MINGW* ]]; then python3() { python "$@"; }; fi

pvesh() {
    if [[ $# == 2 ]]; then echo 104; else [[ $4 != 105 ]]; fi
}
pvesm() {
    echo 'broken dir inactive 0 0 0'
    echo 'nas dir active 40960000 0 40960000'
    if [[ $3 == rootdir ]]; then
        echo 'local-lvm lvmthin active 40960000 0 40960000'
    else
        echo 'local dir active 40960000 0 40960000'
    fi
}
ip() { [[ $4 == vmbr0 || $4 == vmbr1 ]]; }
pveam() {
    echo "pveam $*" >>"$tmp/actions"
    if [[ $1 == available ]]; then echo 'system debian-13-standard_13.0_amd64.tar.zst'; fi
}
pct() { echo "pct $*" >>"$tmp/actions"; }
# Supply scripted answers to the whiptail result descriptor.
whiptail() {
    local answer
    [[ $5 == --output-fd && $6 == 4 ]] || exit 99
    printf '%s\n' "$*" >>"$tmp/dialogs"
    if [[ " $* " == *' --msgbox '* ]]; then return 0; fi
    IFS= read -r answer <&5 || return 1
    [[ $answer != ESC ]] || return 1
    printf '%s' "$answer" >&4
}
exec 3<>"$tmp/terminal"
windows=1
pve 5<<<'1
yes' >"$tmp/status"
grep -q 'CT 104' "$tmp/dialogs"
grep -q 'create 104 local:vztmpl/.*--unprivileged 1 --cores 4 --memory 8192 --swap 512 --rootfs local-lvm:20 .*bridge=vmbr0,ip=dhcp,' "$tmp/actions"
grep -q '4/7' "$tmp/status"
echo 'OK default and host progress'
pve 5<<<'2
105
120
6
4096
3
10
nas
local
vmbr1
2
8.8.8.8/24
192.168.3.40/24
192.168.3.1
yes' >"$tmp/status"
grep -q 'create 120 local:vztmpl/.*--cores 6 --memory 4096 --swap 512 --rootfs nas:10 .*bridge=vmbr1,ip=192.168.3.40/24,gw=192.168.3.1,' "$tmp/actions"
grep -q '192.168.3.40/24  brama 192.168.3.1' "$tmp/dialogs"
echo 'OK advanced, occupied ID, disk minimum and static LAN'
for answers in 'ESC' $'2\nESC' $'2\n121\n4\n4096\n10\nESC' $'1\nESC'; do
    : >"$tmp/actions"
    set +e
    (set -e; pve) 5<<<"$answers" 2>"$tmp/error"
    result=$?
    set -e
    [[ $result == 130 && ! -s $tmp/actions ]]
done
echo 'OK cancel before creating CT'
windows=0
# Redirect only terminal input for the plain-text fallback.
read() {
    if [[ $2 == value || $2 == choice ]]; then
        builtin read "$@" <&5
    else
        builtin read "$@"
    fi
}
pve 5<<<$'\nt' >"$tmp/status"
grep -q 'create 104 local:vztmpl/' "$tmp/actions"
echo 'OK text fallback'
