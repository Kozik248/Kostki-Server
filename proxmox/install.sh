#!/bin/bash
die() { echo "Błąd: $*" >&2; exit 1; }
cancel() { echo "Anulowano instalację." >&2; exit 130; }

init_ui() {
    local rows cols
    exec 3<>/dev/tty || die 'Otwórz interaktywną konsolę hosta.'
    windows=0
    if [[ -t 3 && ${TERM:-dumb} != dumb ]] && command -v whiptail >/dev/null &&
       read -r rows cols < <(stty size <&3) && (( rows >= 20 && cols >= 72 )); then
        windows=1
    fi
    printf '%s\n' '     ____' '    /___/|   K O S T K I   /   SERVER' '    |   |/   Instalator  •  Debian 13' '    |___|' '' >&3
}

# Keep the interface on the terminal and return only the answer to the caller.
dialog_box() {
    local title=$1
    shift
    whiptail --backtitle 'Kostki Server  |  Instalator' --title " $title " \
        --output-fd 4 "$@" 4>&1 <&3 >&3 2>&3 || cancel
}
notice() {
    if (( windows )); then
        dialog_box 'Sprawdź dane' --msgbox "$1" 9 68
    else
        printf '  ! %s\n' "$1" >&3
    fi
}
choose() {
    local title=$1 question=$2 value i
    shift 2
    if (( windows )); then
        dialog_box "$title" --ok-button 'Dalej' --cancel-button 'Anuluj' --menu "$question" 16 70 7 "$@"
        return
    fi
    printf '\n  %s\n  %s\n' "$title" "$question" >&3
    printf '    %s)  %s\n' "$@" >&3
    while true; do
        printf '  Wybór [%s] | q = anuluj > ' "$1" >&3
        IFS= read -r value <&3 || cancel
        value=${value:-$1}
        [[ $value != q ]] || cancel
        for ((i=1; i<=$#; i+=2)); do
            if [[ $value == "${!i}" ]]; then printf '%s' "$value"; return; fi
        done
        notice 'Wybierz pozycję z listy.'
    done
}
ask() {
    local value
    if (( windows )); then
        dialog_box 'Zaawansowane' --ok-button 'Dalej' --cancel-button 'Anuluj' --inputbox "$1" 10 68 "$2"
    else
        printf '  %s [%s] | q = anuluj > ' "$1" "$2" >&3
        IFS= read -r value <&3 || cancel
        [[ $value != q ]] || cancel
        printf '%s' "${value:-$2}"
    fi
}
number() {
    local value
    while true; do
        value=$(ask "$1 ($3–$4)" "$2")
        if [[ $value =~ ^[1-9][0-9]{0,8}$ ]] && (( value >= $3 && value <= $4 )); then
            printf '%s' "$value"; return
        fi
        notice "Wpisz liczbę całkowitą od $3 do $4."
    done
}
confirm() {
    local choice
    if (( windows )); then
        dialog_box 'Podsumowanie' --defaultno --yes-button 'Instaluj' --no-button 'Anuluj' --yesno "$1" 18 70
    else
        printf '\n%s\n\n  Rozpocząć instalację? [t/N] ' "$1" >&3
        IFS= read -r choice <&3 || cancel
        [[ $choice == t || $choice == T ]] || cancel
    fi
}

step() {
    local bar='#######' rest='.......' color='' reset=''
    if [[ -t 1 && ${TERM:-dumb} != dumb && -z ${NO_COLOR:-} ]]; then
        color=$'\033[1;36m'; reset=$'\033[0m'
    fi
    printf '  %s[%s%s] %d/7%s  %s\n' "$color" "${bar:0:$1}" "${rest:$1}" "$1" "$reset" "$2"
}
quiet() {
    local log
    log=$(mktemp)
    if ! "$@" >"$log" 2>&1; then
        tail -n 25 "$log" >&2
        rm -f -- "$log"
        die "Polecenie $1 zakończyło się błędem."
    fi
    rm -f -- "$log"
}
storage() {
    local listing name kind status total used free other
    local -a options=()
    listing=$(pvesm status --content "$1") || die "Nie można odczytać magazynów $1."
    while read -r name kind status total used free other; do
        [[ $status == active && $name =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*$ && $free =~ ^[0-9]+$ ]] || continue
        if [[ $name == "$2" ]]; then
            options=("$name" "$kind • wolne $((free / 1048576)) GiB" "${options[@]}")
        else
            options+=("$name" "$kind • wolne $((free / 1048576)) GiB")
        fi
    done <<<"$listing"
    (( ${#options[@]} )) || die "Brak aktywnego magazynu $1."
    if [[ $mode == 1 ]]; then
        printf '%s' "${options[0]}"
    else
        choose 'Magazyny Proxmox VE' "$3" "${options[@]}"
    fi
}
network() {
    local method address gateway
    while true; do
        bridge=$(ask 'Most sieciowy LAN' vmbr0)
        if [[ $bridge =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,14}$ ]] && ip link show dev "$bridge" >/dev/null 2>&1; then break; fi
        notice 'Podaj nazwę istniejącego mostu sieciowego.'
    done
    method=$(choose 'Sieć' 'Jak przydzielić adres IPv4?' 1 'DHCP • zalecana rezerwacja adresu' 2 'Stały adres IPv4')
    if [[ $method == 2 ]]; then
        while true; do
            address=$(ask 'Prywatny adres IPv4 z maską, np. 192.168.1.50/24' '')
            if [[ $address =~ ^[0-9.]+/([1-9]|[12][0-9]|3[0-2])$ ]] && valid_lan "${address%/*}" 2>/dev/null; then break; fi
            notice 'Podaj poprawny prywatny adres IPv4 z maską.'
        done
        while true; do
            gateway=$(ask 'Brama IPv4' '')
            if valid_lan "$gateway" 2>/dev/null && [[ $gateway != "${address%/*}" ]]; then break; fi
            notice 'Podaj prywatny adres IPv4 bramy inny niż adres kontenera.'
        done
        net="$address,gw=$gateway"
    fi
}
configure() {
    local mode next
    mode=$(choose 'Nowy kontener LXC' 'Wybierz tryb instalacji' \
        1 'Domyślny • 4 vCPU, 8 GiB RAM, 20 GiB, DHCP' \
        2 'Zaawansowany • zasoby, magazyny i sieć')
    next=$(pvesh get /cluster/nextid)
    [[ $next =~ ^[1-9][0-9]{2,8}$ ]] || die 'Brak wolnego numeru CT.'
    id=$next
    if [[ $mode == 2 ]]; then
        while true; do
            id=$(number 'Numer kontenera' "$next" 100 999999999)
            if pvesh get /cluster/nextid --vmid "$id" >/dev/null 2>&1; then break; fi
            notice 'Ten numer CT jest niedostępny.'
        done
        cores=$(number 'Liczba vCPU' 4 1 99)
        ram=$(number 'Pamięć RAM w MiB' 8192 1024 999999)
        disk=$(number 'Dysk w GiB' 20 8 9999)
    fi
    pool=$(storage rootdir local-lvm 'Gdzie zapisać dysk kontenera?')
    cache=$(storage vztmpl local 'Gdzie przechowywać szablony systemu?')
    if [[ $mode == 2 ]]; then
        network
    else
        ip link show dev "$bridge" >/dev/null 2>&1 || die 'Brak vmbr0. Wybierz inny most w trybie zaawansowanym.'
    fi
    confirm "Kostki Server  •  CT $id  •  kostki-server
Debian 13 amd64  |  LXC bez uprawnień roota hosta

Procesor     $cores vCPU
Pamięć       $ram MiB RAM + 512 MiB swap
Dysk         $disk GiB na $pool
Szablony     $cache
Sieć         $bridge  •  ${net/,gw=/  brama }

Utworzyć kontener i uruchomić usługi?"
}
valid_lan() {
    python3 -c 'import ipaddress,sys
ip=ipaddress.IPv4Address(sys.argv[1])
sys.exit(not any(ip in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")))' "$1"
}
pve() {
    for tool in pveam pvesm pct pvesh ip python3; do command -v "$tool" >/dev/null || die "Brak $tool"; done
    local id bridge=vmbr0 pool cache cores=4 ram=8192 disk=20 net=dhcp template target
    [[ -f ${KOSTKI_PAYLOAD:-} ]] || die 'Uruchom wygenerowany plik kostki-install.run'
    [[ $(uname -m) == x86_64 ]] || die 'Wymagany host x86_64'
    configure
    pvesh get /cluster/nextid --vmid "$id" >/dev/null || die 'Numer CT jest już zajęty.'
    step 1 'Przygotowanie szablonu Debian 13'
    quiet pveam update
    template=$(pveam available --section system | awk '$2 ~ /^debian-13-standard_.*_amd64.tar./{print $2}' | sort -V | tail -1)
    [[ -n $template ]] || die 'Brak szablonu Debian 13 amd64 w pveam'
    target="$cache:vztmpl/$template"
    if ! pveam list "$cache" | awk '{print $1}' | grep -Fx "$target" >/dev/null; then quiet pveam download "$cache" "$template"; fi
    step 2 "Tworzenie kontenera CT $id na $pool"
    quiet pct create "$id" "$target" --hostname kostki-server --unprivileged 1 --cores "$cores" --memory "$ram" \
      --swap 512 --rootfs "$pool:$disk" --net0 "name=eth0,bridge=$bridge,ip=$net,type=veth" --onboot 1
    echo "Utworzono CT $id. W razie błędu nie usuwam kontenera."
    step 3 "Uruchamianie CT $id i sprawdzanie sieci"
    pct start "$id"
    for i in {1..60}; do
        if pct exec "$id" -- getent hosts deb.debian.org >/dev/null 2>&1; then break; fi
        sleep 2
    done
    pct exec "$id" -- getent hosts deb.debian.org >/dev/null || die "Brak sieci lub DNS w CT $id"
    step 4 'Przesyłanie pakietu Kostki Server'
    pct exec "$id" -- mkdir -p /root/kostki-install
    pct push "$id" "$KOSTKI_PAYLOAD" /root/kostki-install.tar
    pct exec "$id" -- tar -xf /root/kostki-install.tar -C /root/kostki-install
    pct exec "$id" -- bash /root/kostki-install/install.sh guest
    echo "Konsola kontenera: pct enter $id"
}

guest() {
    [[ ! -d /etc/pve && ! -e /usr/bin/pveversion ]] || die 'Nie instaluj usług na hoście Proxmox'
    . /etc/os-release
    [[ $ID == debian && $VERSION_ID == 13 && $(uname -m) == x86_64 ]] || die 'Wymagany Debian 13 amd64'
    [[ ! -e /opt/kostki/current && ! -e /etc/systemd/system/kostki-master.service ]] || die 'Wykryto poprzednią instalację. Nie nadpisuję usług.'
    export DEBIAN_FRONTEND=noninteractive
    umask 022
    step 5 'Instalowanie pakietów Debiana'
    quiet apt-get update
    quiet apt-get install -y --no-install-recommends python3 python3-flask python3-waitress sudo curl openssh-client ca-certificates iproute2 \
      libx11-6 libxcursor1 libxinerama1 libxi6 libxrandr2 libgl1 libasound2t64 libfontconfig1 libpulse0 libxkbcommon0
    umask 077
    step 6 'Konfigurowanie panelu i katalogu gier'
    local ip version release pass
    # Prefer the source address selected by the kernel for the default route.
    ip=$(ip -4 route get 192.0.2.1 | awk '{for(i=1;i<NF;i++) if($i=="src"){print $(i+1);exit}}')
    valid_lan "$ip" || die 'Brak prywatnego IPv4 kontenera. Sprawdź adres i trasę domyślną.'
    for port in 8080 8787 8788; do
        [[ -z $(ss -lntH "sport = :$port") ]] || die "Zajęty port $port"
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
    [[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die 'Błędny numer wersji'
    release=/opt/kostki/releases/$version
    [[ ! -e $release ]] || die 'Katalog wydania już istnieje'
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
    visudo -cf /etc/sudoers.d/kostki
    pass=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')
    printf '%s\n' "$pass" | /usr/local/sbin/kostki-admin password
    if [[ -f publisher.pub ]]; then /usr/local/sbin/kostki-admin trust publisher.pub; fi
    systemctl daemon-reload
    step 7 'Uruchamianie i sprawdzanie usług'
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
    [[ $(curl -sS --noproxy '*' -o /dev/null -w '%{http_code}' "http://$ip:8080/health") == 200 ]] || die 'Panel nie odpowiada'
    printf '\n  ✓  Kostki Server %s  |  Instalacja zakończona\n\n' "$version"
    printf 'Panel LAN: http://%s:8080\nKatalog LAN: %s:8787\nHasło administratora (zapisz teraz): %s\n' "$ip" "$ip" "$pass"
    echo 'Zmiana hasła w kontenerze: kostki-admin password'
    echo 'Katalog działa bez gry. Aby uruchomić własny świat, dodaj eksport do /opt/kostki/game.'
    echo 'Zaloguj się w zaufanej sieci lokalnej. Dostęp przez domenę możesz włączyć w zakładce Sieć.'
}
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    set -Eeuo pipefail
    shopt -s inherit_errexit
    export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
    umask 077
    [[ $EUID == 0 ]] || die 'Uruchom jako root.'
    cd -- "$(dirname -- "$0")"
    [[ -f SHA256SUMS ]] || die 'Brak sum kontrolnych'
    sha256sum --quiet -c SHA256SUMS
    if [[ ${1:-} == guest ]]; then
        guest
    elif command -v pct >/dev/null && [[ -d /etc/pve ]]; then
        init_ui
        pve
    else
        init_ui
        confirm 'Zainstalować usługi bezpośrednio na osobnym Debianie 13?'
        guest
    fi
fi
