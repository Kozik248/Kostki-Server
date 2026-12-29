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
# Feed scripted answers to the result descriptor. Never run real host tools.
HOME=$tmp
hostname() { echo pve-test; }
whiptail() {
    local answer
    [[ $5 == --output-fd && $6 == 4 ]] || exit 99
    printf '%s\n' "$*" >>"$tmp/dialogs"
    if [[ " $* " == *' --msgbox '* ]]; then return 0; fi
    IFS= read -r answer <&5 || return 255
    case $answer in
        ESC) return 255 ;;
        BACK) return 1 ;;
        yes) [[ " $* " == *' --yesno '* ]] || return 255 ;;
        *) printf '%s' "$answer" >&4 ;;
    esac
}
exec 3<>"$tmp/terminal"
windows=1
pve 5<<<'1
yes' >"$tmp/status"
grep -q 'Community-Scripts Options.*--notags' "$tmp/dialogs"
grep -q '20 60 9 1 Default Install 2 Advanced Install 3 User Defaults 4 Settings' "$tmp/dialogs"
grep -q 'Container ID: 104' "$tmp/dialogs"
grep -q 'create 104 local:vztmpl/.*--unprivileged 1 --cores 4 --memory 8192 --swap 512 --rootfs local-lvm:20 .*bridge=vmbr0,ip=dhcp,' "$tmp/actions"
grep -q '4/7' "$tmp/status"
grep -q 'Using Default Settings on node pve-test' "$tmp/status"
grep -q '✔️  Transferred Kostki Server' "$tmp/status"
cat "$tmp/status"
echo 'OK default and host progress'
pve 5<<<'2
105
120
3
10
6
4096
nas
local
vmbr1
static
8.8.8.8/24
192.168.3.40/24
192.168.3.1
BACK

yes' >"$tmp/status"
grep -q 'create 120 local:vztmpl/.*--cores 6 --memory 4096 --swap 512 --rootfs nas:10 .*bridge=vmbr1,ip=192.168.3.40/24,gw=192.168.3.1,' "$tmp/actions"
grep -q '192.168.3.40/24  Gateway: 192.168.3.1' "$tmp/dialogs"
grep -q 'Step 10/10.*GATEWAY.*Next.*Back' "$tmp/dialogs"
grep -q '10 58 192.168.3.1' "$tmp/dialogs"
echo 'OK advanced, occupied ID, disk minimum, static LAN and Back'
pve 5<<<'2
BACK
4
1
12
2
3072
vmbr1
yes
3
yes' >"$tmp/status"
grep -q 'create 104 local:vztmpl/.*--cores 2 --memory 3072 --swap 512 --rootfs local-lvm:12 .*bridge=vmbr1,ip=dhcp,' "$tmp/actions"
grep -q 'Using User Defaults' "$tmp/status"
echo 'OK settings and user defaults'
for answers in 'ESC' $'2\nESC' $'2\n121\n10\n4\n4096\nESC' $'1\nESC' $'1\nBACK\nBACK' $'4\n3\nESC'; do
    : >"$tmp/actions"
    set +e
    (set -e; pve) 5<<<"$answers" 2>"$tmp/error"
    result=$?
    set -e
    [[ $result == 130 && ! -s $tmp/actions ]]
done
echo 'OK cancel before creating CT'
windows=0
read() {
    if [[ $2 == reply ]]; then
        builtin read "$@" <&5
    else
        builtin read "$@"
    fi
}
pve 5<<<$'\ny' >"$tmp/status"
grep -q 'create 104 local:vztmpl/' "$tmp/actions"
echo 'OK text fallback'
(
    colors tty
    step 1 'Testing spinner'
    sleep 0.35
    done_step 'Finished'
    [[ -z $spinner_pid ]]
) >"$tmp/spinner"
grep -q 'Testing spinner' "$tmp/spinner"
grep -q 'Finished' "$tmp/spinner"
echo 'OK animated progress'
