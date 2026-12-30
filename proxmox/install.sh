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

windows=0 rows=24 cols=80 animate=0 verbose=no
green='' blue='' red='' yellow='' reset='' label='' value_color=''
spinner_pid='' current='' progress=''
colors() {
    if [[ $1 == tty ]]; then
        animate=1
        blue=$'\e[1;36m' red=$'\e[1;31m' green=$'\e[1;92m' yellow=$'\e[93m'
        label=$'\e[1;32m' value_color=$'\e[4;92m' reset=$'\e[m'
    fi
}
header_info() {
    if (( animate )); then printf '\033[H\033[2J'; fi
    if (( cols < 67 )); then printf 'Kostki Server\n\n'; return; fi
    cat <<'BANNER'
    __ __           __  __    _    _____
   / //_/___  _____/ /_/ /__ (_)  / ___/___  ______   _____  _____
  / ,< / __ \/ ___/ __/ //_/ /   \__ \/ _ \/ ___/ | / / _ \/ ___/
 / /| / /_/ (__  ) /_/ ,< / /   ___/ /  __/ /   | |/ /  __/ /
/_/ |_\____/____/\__/_/|_/_/   /____/\___/_/    |___/\___/_/

BANNER
}
init_ui() {
    exec 3<>/dev/tty || die 'Open an interactive terminal on the host.'
    if [[ -t 3 && ${TERM:-dumb} != dumb ]]; then
        if [[ -z ${NO_COLOR:-} ]]; then colors tty; fi
        if read -r rows cols < <(stty size <&3) && (( rows >= 22 && cols >= 64 )) &&
           command -v whiptail >/dev/null; then windows=1; fi
    fi
    header_info
}

# One spinner at a time. Always stop it before reporting a failure or exiting.
stop_spinner() {
    if [[ -n $spinner_pid ]]; then
        kill "$spinner_pid" 2>/dev/null || :
        wait "$spinner_pid" 2>/dev/null || :
        spinner_pid=''
        printf '\r\033[2K'
    fi
}
failed() {
    stop_spinner
    if [[ -n $current ]]; then
        printf '  ✖️  %s%s failed%s\n' "$red" "$current" "$reset" >&2
        current=''
    fi
}
die() { failed; printf '  ✖️  %s%s%s\n' "$red" "$*" "$reset" >&2; exit 1; }
cancel() { printf '  ✖️  Installation cancelled.\n' >&2; exit 130; }
spin() {
    local frame
    while true; do
        for frame in ⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧ ⠇ ⠏; do
            printf '\r\033[2K%s%s %s%s' "$yellow" "$frame" "$current" "$reset"
            sleep 0.1
        done
    done
}
step() {
    progress=$1 current=$2
    if (( animate )) && [[ $verbose == no ]]; then
        spin </dev/null &
        spinner_pid=$!
    else
        printf '  ⏳  [%s/7] %s\n' "$progress" "$current"
    fi
}
done_step() {
    stop_spinner
    printf '  ✔️  %s%s%s\n' "$green" "$1" "$reset"
    current=''
}
quiet() {
    local log
    if [[ $verbose == yes ]]; then "$@"; return; fi
    log=$(mktemp)
    if ! "$@" >"$log" 2>&1; then
        failed
        tail -n 25 "$log" >&2
        rm -f -- "$log"
        die "$1 failed."
    fi
    rm -f -- "$log"
}

# fd 3 is the controlling terminal. fd 4 carries only the chosen value.
# Cancel goes back one screen. Escape exits without starting deployment.
dialog_box() {
    local title=$1 backtitle='Proxmox VE Helper Scripts' rc
    shift
    if [[ -n ${page:-} ]]; then backtitle+=" [Step $page/$total]"; fi
    reply=''
    if reply=$(whiptail --backtitle "$backtitle" --title "$title" \
        --output-fd 4 "$@" 4>&1 <&3 >&3 2>&3); then return 0; else rc=$?; fi
    if (( rc == 1 )); then return 1; fi
    cancel
}
notice() {
    if (( windows )); then
        dialog_box 'Kostki Server' --msgbox "$1" 10 58 || cancel
    else
        printf '\n  %s\n' "$1" >&3
    fi
}
text_input() {
    printf '  %s [%s] (b = Back, q = Exit Script) > ' "$1" "$2" >&3
    IFS= read -r reply <&3 || cancel
    [[ $reply != q ]] || cancel
    [[ $reply != b ]] || return 1
    reply=${reply:-$2}
}
menu() {
    local title=$1 prompt=$2 preset=$3 i
    shift 3
    local -a opts=(--ok-button Next --cancel-button Back --default-item "$preset")
    local size=(14 58 6)
    case "$title" in
        'Community-Scripts Options')
            opts=(--ok-button Select --cancel-button 'Exit Script' --notags --default-item 1)
            size=(20 60 9) ;;
        'Community-Scripts SETTINGS Menu')
            opts=(--ok-button Select --cancel-button 'Exit Script')
            size=(20 60 9) ;;
    esac
    if (( windows )); then
        dialog_box "$title" "${opts[@]}" --menu "$prompt" "${size[@]}" "$@"
        return $?
    fi
    printf '\n  %s\n%s\n' "$title" "$prompt" >&3
    printf '    %s)  %s\n' "$@" >&3
    while true; do
        text_input Select "$preset" || return 1
        for ((i=1; i<=$#; i+=2)); do
            if [[ $reply == "${!i}" ]]; then return 0; fi
        done
        notice 'Select an item from the list.'
    done
}
ask() {
    if (( windows )); then
        dialog_box "$1" --ok-button Next --cancel-button Back --inputbox $'\n'"$2" 10 58 "$3" || return 1
        reply=${reply:-$3}
    else
        text_input "$2" "$3"
    fi
}
number() {
    while true; do
        ask "$1" "$2" "$3" || return 1
        if [[ $reply =~ ^[1-9][0-9]{0,8}$ ]] && (( reply >= $4 && reply <= $5 )); then return 0; fi
        notice "Enter a whole number from $4 to $5."
    done
}
confirm() {
    local height=20
    if (( windows )); then
        if (( rows >= 34 )); then height=32; fi
        dialog_box 'CONFIRM SETTINGS' --yes-button "$2" --no-button Back --yesno "$1" "$height" 62
    else
        printf '\n%s\n' "$1" >&3
        text_input "$2? y/N" n || return 1
        [[ $reply == y || $reply == Y ]]
    fi
}

storage_options() {
    local listing name kind status total_kib used free other
    local -n options=$1
    listing=$(pvesm status --content "$2") || die "Could not read $2 storage."
    while read -r name kind status total_kib used free other; do
        [[ $status == active && $name =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*$ && $free =~ ^[0-9]+$ ]] || continue
        if [[ $name == "$3" ]]; then
            options=("$name" "$kind ($((free / 1048576)) GiB free)" "${options[@]}")
        else
            options+=("$name" "$kind ($((free / 1048576)) GiB free)")
        fi
    done <<<"$listing"
    (( ${#options[@]} )) || die "No active storage for $2."
}
valid_bridge() {
    [[ $1 =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,14}$ ]] && ip link show dev "$1" >/dev/null 2>&1
}
# User Defaults are Kostki-specific data, never sourced as shell code.
user_defaults() {
    local -a fields=()
    if [[ -f $prefs ]]; then
        mapfile -t fields <"$prefs"
        if (( ${#fields[@]} == 4 )) &&
           [[ ${fields[0]} =~ ^[1-9][0-9]{0,3}$ && ${fields[1]} =~ ^[1-9][0-9]?$ &&
              ${fields[2]} =~ ^[1-9][0-9]{3,5}$ ]] &&
           (( fields[0] >= 8 && fields[2] >= 1024 )) && valid_bridge "${fields[3]}"; then
            disk=${fields[0]} cores=${fields[1]} ram=${fields[2]} bridge=${fields[3]}
        else
            notice 'Invalid user defaults or missing bridge. Edit your settings first.'
            return 1
        fi
    else
        notice 'No user defaults found. Open Settings to save your preferred resources and network bridge.'
        return 1
    fi
}
settings() {
    local page='' total=4 disk=20 cores=4 ram=8192 bridge=vmbr0 temp
    while true; do
        case "$page" in
            '') menu 'Community-Scripts SETTINGS Menu' $'\n\nChoose a settings option:\n\nUse Arrow keys to navigate, ENTER to select, TAB for buttons.' 1 \
                1 'Edit User Defaults' 2 "Verbose Mode ($verbose)" 3 'Back to Main Menu' || cancel
                case $reply in
                    1) if [[ -f $prefs ]]; then user_defaults || :; fi; page=1 ;;
                    2) if [[ $verbose == yes ]]; then verbose=no; else verbose=yes; fi ;;
                    3) return ;;
                esac
                continue ;;
            1) if number 'DISK SIZE' 'Set Disk Size in GB' "$disk" 8 9999; then disk=$reply; else page=''; continue; fi ;;
            2) if number 'CPU CORES' 'Set CPU Cores' "$cores" 1 99; then cores=$reply; else page=1; continue; fi ;;
            3) if number 'RAM SIZE' 'Set RAM Size in MiB' "$ram" 1024 999999; then ram=$reply; else page=2; continue; fi ;;
            4) if ! ask 'NETWORK BRIDGE' 'Set Network Bridge' "$bridge"; then page=3; continue; fi
               if ! valid_bridge "$reply"; then notice 'Network bridge not found.'; continue; fi
               bridge=$reply
               if confirm "Disk Size: $disk GiB
CPU Cores: $cores
RAM Size: $ram MiB
Bridge: $bridge

Save Kostki Server defaults to $prefs?" Save; then
                   temp=$(mktemp "$prefs.XXXXXX")
                   printf '%s\n' "$disk" "$cores" "$ram" "$bridge" >"$temp"
                   mv -f -- "$temp" "$prefs"
                   page=''
                   notice 'User defaults saved.'
                   return
               fi
               continue ;;
        esac
        page=$((page+1))
    done
}

advanced() {
    local page=1 total=8 method=dhcp address='' gateway=''
    while (( page > 0 )); do
        case $page in
            1) if number 'CONTAINER ID' 'Set Container ID' "$id" 100 999999999; then
                   if ! pvesh get /cluster/nextid --vmid "$reply" >/dev/null 2>&1; then
                       notice 'Container/VM ID already in use.'; continue
                   fi
                   id=$reply
               else return 1; fi ;;
            2) if number 'DISK SIZE' 'Set Disk Size in GB' "$disk" 8 9999; then disk=$reply; else page=1; continue; fi ;;
            3) if number 'CPU CORES' 'Set CPU Cores' "$cores" 1 99; then cores=$reply; else page=2; continue; fi ;;
            4) if number 'RAM SIZE' 'Set RAM Size in MiB' "$ram" 1024 999999; then ram=$reply; else page=3; continue; fi ;;
            5) if menu 'CONTAINER STORAGE' $'\nSelect Container Storage' "$pool" "${pools[@]}"; then pool=$reply; else page=4; continue; fi ;;
            6) if menu 'TEMPLATE STORAGE' $'\nSelect Template Storage' "$cache" "${caches[@]}"; then cache=$reply; else page=5; continue; fi ;;
            7) if ! ask 'NETWORK BRIDGE' 'Set Network Bridge' "$bridge"; then page=6; continue; fi
               if ! valid_bridge "$reply"; then notice 'Network bridge not found.'; continue; fi
               bridge=$reply ;;
            8) if ! menu 'IPv4 CONFIGURATION' $'\nSelect IPv4 Configuration' "$method" dhcp 'Automatic (DHCP)' static 'Static IPv4'; then page=7; continue; fi
               method=$reply
               if [[ $method == dhcp ]]; then net=dhcp; total=8; page=11; continue; fi
               total=10 ;;
            9) if ! ask 'STATIC IPv4 ADDRESS' 'Set IPv4 Address (e.g. 192.168.1.50/24)' "$address"; then page=8; continue; fi
               if [[ ! $reply =~ ^[0-9.]+/([1-9]|[12][0-9]|3[0-2])$ ]] || ! valid_lan "${reply%/*}" 2>/dev/null; then
                   notice 'Enter a private IPv4 address with a CIDR prefix.'; continue
               fi
               address=$reply ;;
            10) if ! ask 'GATEWAY' 'Set Gateway IP Address' "$gateway"; then page=9; continue; fi
                if [[ $reply == "${address%/*}" ]] || ! valid_lan "$reply" 2>/dev/null; then
                    notice 'Enter a private gateway IP different from the container IP.'; continue
                fi
                gateway=$reply net="$address,gw=$reply" ;;
            11) page=''
                if review; then return 0; fi
                page=$total; continue ;;
        esac
        page=$((page+1))
    done
}
review() {
    confirm "Container Type: Unprivileged
Container ID: $id
Hostname: kostki-server
Operating System: Debian 13
Disk Size: $disk GiB ($pool)
CPU Cores: $cores
RAM Size: $ram MiB
Template Storage: $cache
Bridge: $bridge
IPv4: ${net/,gw=/  Gateway: }

Create Kostki Server LXC with these settings?" 'Create LXC'
}
detail() { printf '  %s  %s%s: %s%s%s\n' "$1" "$label" "$2" "$value_color" "$3" "$reset"; }
summary() {
    local icon='⚙️' paint=$blue type='Default Settings'
    case $mode in
        2) icon='🧩'; paint=$red; type='Advanced Settings' ;;
        3) type='User Defaults' ;;
    esac
    header_info
    printf '  %s  %sUsing %s on node %s%s\n' "$icon" "$paint" "$type" "$(hostname -s)" "$reset"
    detail '🆔' 'Container ID' "$id"
    detail '🖥️' 'Operating System' 'debian (13)'
    detail '📦' 'Container Type' 'Unprivileged'
    if [[ $mode == 2 ]]; then detail '🏠' 'Hostname' 'kostki-server'; fi
    detail '💾' 'Disk Size' "$disk GiB"
    detail '🧠' 'CPU Cores' "$cores"
    detail '🛠️' 'RAM Size' "$ram MiB"
    if [[ $mode != 1 ]]; then
        detail '🌉' 'Bridge' "$bridge"
        detail '📡' 'IPv4' "${net/,gw=/  Gateway: }"
    fi
    if [[ $verbose == yes ]]; then detail '🔍' 'Verbose Mode' Enabled; fi
    printf '  🚀  %sCreating a Kostki Server LXC using the above %s%s\n\n' "$paint" "${type,,}" "$reset"
}
configure() {
    local mode reply next page='' prefs="${HOME:-/root}/.kostki-server.defaults"
    local -a pools=() caches=()
    next=$(pvesh get /cluster/nextid)
    [[ $next =~ ^[1-9][0-9]{2,8}$ ]] || die 'No free container ID.'
    storage_options pools rootdir local-lvm
    storage_options caches vztmpl local
    while true; do
        menu 'Community-Scripts Options' $'\nChoose an option:\n Use TAB or Arrow keys to navigate, ENTER to select.\n' 1 \
            1 'Default Install' 2 'Advanced Install' 3 'User Defaults' 4 Settings || cancel
        mode=$reply
        id=$next pool=${pools[0]} cache=${caches[0]} bridge=vmbr0 cores=4 ram=8192 disk=20 net=dhcp
        case $mode in
            4) settings; continue ;;
            2) advanced || continue ;;
            1|3)
                if [[ $mode == 3 ]]; then user_defaults || continue; fi
                if ! valid_bridge "$bridge"; then notice 'Bridge unavailable. Use Advanced Install.'; continue; fi
                review || continue ;;
            *) cancel ;;
        esac
        summary
        return
    done
}
valid_lan() {
    python3 -c 'import ipaddress,sys
ip=ipaddress.IPv4Address(sys.argv[1])
sys.exit(not any(ip in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")))' "$1"
}
pve() {
    for tool in pveam pvesm pct pvesh ip python3; do command -v "$tool" >/dev/null || die "Missing $tool"; done
    local id bridge=vmbr0 pool cache cores=4 ram=8192 disk=20 net=dhcp template target
    [[ -f ${KOSTKI_PAYLOAD:-} ]] || die 'Run the packaged kostki-install.run file.'
    [[ $(uname -m) == x86_64 ]] || die 'An x86_64 host is required.'
    configure
    pvesh get /cluster/nextid --vmid "$id" >/dev/null || die 'Container ID is already in use.'
    step 1 'Preparing Debian 13 Template'
    quiet pveam update
    template=$(pveam available --section system | awk '$2 ~ /^debian-13-standard_.*_amd64.tar./{print $2}' | sort -V | tail -1)
    [[ -n $template ]] || die 'No Debian 13 amd64 template found.'
    target="$cache:vztmpl/$template"
    if ! pveam list "$cache" | awk '{print $1}' | grep -Fx "$target" >/dev/null; then quiet pveam download "$cache" "$template"; fi
    done_step "Prepared Debian 13 Template on $cache"
    step 2 "Creating LXC Container $id"
    quiet pct create "$id" "$target" --hostname kostki-server --unprivileged 1 --cores "$cores" --memory "$ram" \
      --swap 512 --rootfs "$pool:$disk" --net0 "name=eth0,bridge=$bridge,ip=$net,type=veth" --onboot 1
    done_step "Created LXC Container $id on $pool"
    step 3 "Starting LXC Container $id"
    quiet pct start "$id"
    for i in {1..60}; do
        if pct exec "$id" -- getent hosts deb.debian.org >/dev/null 2>&1; then break; fi
        sleep 2
    done
    pct exec "$id" -- getent hosts deb.debian.org >/dev/null || die "No network or DNS in container $id"
    done_step "Started LXC Container $id and verified network"
    step 4 'Transferring Kostki Server'
    pct exec "$id" -- mkdir -p /root/kostki-install
    pct push "$id" "$KOSTKI_PAYLOAD" /root/kostki-install.tar
    pct exec "$id" -- tar -xf /root/kostki-install.tar -C /root/kostki-install
    done_step 'Transferred Kostki Server'
    local output=plain
    if (( animate )); then output=tty; fi
    pct exec "$id" -- bash /root/kostki-install/install.sh guest "$output" "$verbose"
    echo "  Container console: pct enter $id"
}

install_update_command() {
    local target=$1/update fallback=$1/kostki-update existing
    [[ -d $1 ]] || install -d -m 755 "$1"
    if [[ -L $fallback || ( -e $fallback && ! -f $fallback ) ]]; then
        die "Unexpected file at $fallback."
    fi
    if [[ -e $fallback ]] && ! grep -Fq '# Kostki console client.' "$fallback"; then
        die "Refusing to overwrite $fallback."
    fi
    install -m 755 update.sh "$fallback"
    existing=$(command -v update || :)
    if [[ -L $target && $(readlink "$target") == "$fallback" ]]; then
        :
    elif [[ -n $existing || -e $target || -L $target ]]; then
        printf '  💡  Existing update command preserved. Run kostki-update instead.\n'
        return
    else
        ln -s "$fallback" "$target"
    fi
    printf '  ✔️  Run update as root inside this container to update Kostki Server.\n'
}
enable_update() {
    [[ ! -d /etc/pve && ! -e /usr/bin/pveversion && -s /opt/kostki/current/VERSION &&
       -x /usr/local/sbin/kostki-updater && -f /etc/systemd/system/kostki-update.service ]] ||
        die 'Run --enable-update inside an existing Kostki Server container.'
    [[ -s publisher.pub && -s /etc/kostki/signers ]] &&
        grep -Fxq "kostki $(cat publisher.pub)" /etc/kostki/signers ||
        die 'This installation does not trust this publisher.'
    local update_state
    update_state=$(systemctl show kostki-update.service -p ActiveState --value)
    if [[ $update_state != inactive && $update_state != failed ]]; then
        die 'Wait for the current update to finish.'
    fi
    install -m 755 updater.py /usr/local/sbin/kostki-updater
    install_update_command /usr/local/bin
}

guest() {
    [[ ! -d /etc/pve && ! -e /usr/bin/pveversion ]] || die 'Do not install services on the Proxmox host.'
    . /etc/os-release
    [[ $ID == debian && $VERSION_ID == 13 && $(uname -m) == x86_64 ]] || die 'Debian 13 amd64 required.'
    [[ ! -e /opt/kostki/current && ! -e /etc/systemd/system/kostki-master.service ]] || die 'Existing installation detected. Refusing to overwrite services.'
    export DEBIAN_FRONTEND=noninteractive
    umask 022
    step 5 'Installing Dependencies'
    quiet apt-get update
    quiet apt-get install -y --no-install-recommends whiptail python3 python3-flask python3-waitress sudo curl openssh-client ca-certificates iproute2 \
      libx11-6 libxcursor1 libxinerama1 libxi6 libxrandr2 libgl1 libasound2t64 libfontconfig1 libpulse0 libxkbcommon0
    umask 077
    done_step 'Installed Dependencies'
    step 6 'Configuring Kostki Server'
    local ip version release pass
    # Prefer the source address selected by the kernel for the default route.
    ip=$(ip -4 route get 192.0.2.1 | awk '{for(i=1;i<NF;i++) if($i=="src"){print $(i+1);exit}}')
    valid_lan "$ip" || die 'Private IPv4 missing. Check the address and default route.'
    for port in 8080 8787 8788; do
        [[ -z $(ss -lntH "sport = :$port") ]] || die "Port $port already in use"
    done
    for user in kostki-panel kostki-master kostki-world; do
        id "$user" >/dev/null 2>&1 || useradd --system --user-group --no-create-home --shell /usr/sbin/nologin "$user"
    done
    install -d -m 755 /etc/kostki /opt/kostki /opt/kostki/releases /var/lib/kostki-updates
    printf '%s\n' "$ip" >/etc/kostki/ip
    chmod 644 /etc/kostki/ip
    mkdir -p app
    tar -xzf kostki-server.tar.gz -C app
    version=$(cat app/VERSION)
    [[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die 'Invalid version number'
    release=/opt/kostki/releases/$version
    [[ ! -e $release ]] || die 'Release directory already exists.'
    cp -R app "$release"
    chmod -R u=rwX,go=rX "$release"
    install -d -m 755 /opt/kostki/game
    ln -s "$release" /opt/kostki/current
    install -d -m 755 -o kostki-panel -g kostki-panel /var/lib/kostki-panel
    install -d -m 700 -o kostki-world -g kostki-world /var/lib/kostki-world
    printf '%s\n' '{"name":"Pierwsza baza","port":42069,"interval":5,"boot":false,"public":false}' >/var/lib/kostki-panel/world.json
    chown kostki-panel:kostki-panel /var/lib/kostki-panel/world.json
    chmod 644 /var/lib/kostki-panel/world.json
    install -m 755 action.sh /usr/local/sbin/kostki-action
    install -m 755 admin.py /usr/local/sbin/kostki-admin
    install -m 755 updater.py /usr/local/sbin/kostki-updater
    install -m 644 units/* /etc/systemd/system/
    printf '%s\n' 'kostki-panel ALL=(root) NOPASSWD: /usr/local/sbin/kostki-action' > /etc/sudoers.d/kostki
    chmod 440 /etc/sudoers.d/kostki
    visudo -cf /etc/sudoers.d/kostki >/dev/null
    pass=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')
    printf '%s\n' "$pass" | /usr/local/sbin/kostki-admin password
    if [[ -f publisher.pub ]]; then /usr/local/sbin/kostki-admin trust publisher.pub >/dev/null; fi
    systemctl daemon-reload
    done_step 'Configured Kostki Server'
    step 7 'Starting Services'
    systemctl --quiet enable --now kostki-master.service kostki-panel.service kostki-boot.service kostki-update.timer
    for attempt in {1..30}; do
        if curl -fs --max-time 2 --noproxy '*' "http://$ip:8787/v1/games" >/dev/null &&
           curl -fs --max-time 2 --noproxy '*' "http://127.0.0.1:8788/v1/games" >/dev/null &&
           [[ $(curl -s --max-time 2 --noproxy '*' -o /dev/null -w '%{http_code}' "http://$ip:8080/health") == 200 ]]; then
            break
        fi
        sleep 1
    done
    curl -fsS -o /dev/null --noproxy '*' "http://$ip:8787/v1/games"
    curl -fsS -o /dev/null --noproxy '*' 'http://127.0.0.1:8788/v1/games'
    systemctl is-active --quiet kostki-panel.service
    [[ $(curl -sS --noproxy '*' -o /dev/null -w '%{http_code}' "http://$ip:8080/health") == 200 ]] || die 'Panel health check failed.'
    done_step 'Started and verified Kostki Server services'
    install_update_command /usr/local/bin
    done_step 'Completed successfully!'
    printf '\n  🚀  %sKostki Server %s setup has been successfully initialized!%s\n' "$green" "$version" "$reset"
    printf '  💡  %sAccess it using the following URL:%s\n' "$yellow" "$reset"
    printf '  🌐  %shttp://%s:8080%s\n' "$value_color" "$ip" "$reset"
    printf '\n      Game directory: %s:8787\n      Admin password (save it now): %s\n\n' "$ip" "$pass"
    printf '  Change password inside the container with kostki-admin password\n'
    printf '  Use a trusted LAN. Configure HTTPS later in the Network tab (Sieć).\n'
    printf '  To host a world, add your game export to /opt/kostki/game.\n'
}
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    set -Eeuo pipefail
    shopt -s inherit_errexit
    export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
    umask 077
    trap 'failed' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    [[ $EUID == 0 ]] || die 'Run as root.'
    cd -- "$(dirname -- "$0")"
    [[ -f SHA256SUMS ]] || die 'Missing checksums.'
    sha256sum --quiet -c SHA256SUMS
    if [[ ${1:-} == --enable-update ]]; then
        enable_update
    elif [[ ${1:-} == guest ]]; then
        colors "${2:-plain}"
        verbose=${3:-no}
        guest
    elif command -v pct >/dev/null && [[ -d /etc/pve ]]; then
        init_ui
        pve
    else
        init_ui
        confirm 'Install Kostki Server directly on this Debian 13 host?' Install || cancel
        guest
    fi
fi
