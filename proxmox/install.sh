#!/bin/bash
set -Eeuo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
umask 077
die() { echo "Błąd: $*" >&2; exit 1; }
[[ $EUID == 0 ]] || die 'Uruchom jako root.'
source_dir=$(cd -- "$(dirname -- "$0")" && pwd)
cd "$source_dir"
ask() {
    local value
    read -r -p "$1 [$2] > " value </dev/tty || die "Brak odpowiedzi z terminala"
    printf '%s' "$value" | grep -q '[[:cntrl:]]' && die "Nieprawidłowa wartość"
    if [[ -z $value ]]; then value=$2; fi
    printf '%s' "$value"
}
confirm() {
    local choice
    read -r -p 'Kontynuować? [t/N] ' choice </dev/tty
    [[ $choice == t || $choice == T ]] || die 'Anulowano.'
}
valid_lan() {
    python3 -c 'import ipaddress,sys
ip=ipaddress.IPv4Address(sys.argv[1])
sys.exit(not any(ip in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")))' "$1"
}
pve() {
    for tool in pveam pvesm pct pvesh python3; do command -v "$tool" >/dev/null || die "Brak $tool"; done
    printf '\n=== KOSTKI | Kreator LXC dla Proxmox VE ===\n'
    pvesm status
    local id bridge pool cache mode cores=4 ram=8192 disk=20 net=dhcp gw='' template target
    [[ -f ${KOSTKI_PAYLOAD:-} ]] || die 'Uruchom wygenerowany plik kostki-install.run'
    [[ $(uname -m) == x86_64 ]] || die 'Wymagany host x86_64'
    id=$(ask 'Numer nowego kontenera' "$(pvesh get /cluster/nextid)")
    [[ $id =~ ^[1-9][0-9]{2,8}$ ]] || die 'Nieprawidłowy ID'
    pvesh get /cluster/nextid --vmid "$id" >/dev/null || die 'Zajęty ID'
    pool=$(ask 'Magazyn dysków LXC' 'local-lvm')
    cache=$(ask 'Magazyn szablonów' 'local')
    bridge=$(ask 'Most LAN' 'vmbr0')
    [[ $pool =~ ^[a-zA-Z0-9_-]+$ && $cache =~ ^[a-zA-Z0-9_-]+$ && $bridge =~ ^[a-zA-Z0-9_-]+$ ]] || die 'Błędna nazwa'
    ip link show "$bridge" >/dev/null
    pvesm status --content rootdir | awk -v s="$pool" '$1==s && $3=="active"{ok=1} END{exit !ok}' || die 'Magazyn nie obsługuje LXC'
    pvesm status --content vztmpl | awk -v s="$cache" '$1==s && $3=="active"{ok=1} END{exit !ok}' || die 'Brak magazynu szablonów'
    mode=$(ask '1 = standard 4 vCPU, 8192 MiB, 20 GiB | 2 = własne zasoby' 1)
    if [[ $mode == 2 ]]; then
        cores=$(ask 'Liczba rdzeni' 4)
        ram=$(ask 'Pamięć MiB' 8192)
        disk=$(ask 'Dysk GiB' 20)
        [[ $cores =~ ^[1-9][0-9]?$ && $ram =~ ^[1-9][0-9]{3,5}$ && $disk =~ ^[1-9][0-9]{0,3}$ ]] || die 'Błędne zasoby'
        (( disk >= 8 && ram >= 1024 )) || die 'Minimum 8 GiB i 1024 MiB'
    elif [[ $mode != 1 ]]; then die 'Nieznany tryb'; fi
    net=$(ask 'IP z maską np. 192.168.1.50/24 lub dhcp z rezerwacją' dhcp)
    if [[ $net != dhcp ]]; then
        python3 -c 'import ipaddress,sys; assert "/" in sys.argv[1]; ipaddress.IPv4Interface(sys.argv[1])' "$net"
        valid_lan "$(cut -d/ -f1 <<<"$net")" || die 'Wymagany adres prywatny'
        gw=$(ask 'Brama IPv4' '')
        valid_lan "$gw" || die 'Nieprawidłowa brama'
        net="$net,gw=$gw"
    fi
    echo "Nowy nieuprzywilejowany kontener $id, Debian 13, $cores vCPU, $ram MiB, $pool $disk GiB, $bridge $net"
    echo "Domena https://$domain, zaufany adres Nginxa $proxy"
    confirm
    pveam update
    template=$(pveam available --section system | awk '$2 ~ /^debian-13-standard_.*_amd64.tar./{print $2}' | sort -V | tail -1)
    [[ -n $template ]] || die 'Brak szablonu Debian 13 amd64 w pveam'
    target="$cache:vztmpl/$template"
    if ! pveam list "$cache" | awk '{print $1}' | grep -Fx "$target" >/dev/null; then pveam download "$cache" "$template"; fi
    pct create "$id" "$target" --hostname kostki-server --unprivileged 1 --cores "$cores" --memory "$ram" \
      --swap 512 --rootfs "$pool:$disk" --net0 "name=eth0,bridge=$bridge,ip=$net,type=veth" --onboot 1
    echo "Utworzono CT $id. W razie błędu nie usuwam kontenera."
    pct start "$id"
    for i in {1..60}; do
        if pct exec "$id" -- getent hosts deb.debian.org >/dev/null 2>&1; then break; fi
        sleep 2
    done
    pct exec "$id" -- getent hosts deb.debian.org >/dev/null || die "Brak sieci lub DNS w CT $id"
    pct exec "$id" -- mkdir -p /root/kostki-install
    pct push "$id" "$KOSTKI_PAYLOAD" /root/kostki-install.tar
    pct exec "$id" -- tar -xf /root/kostki-install.tar -C /root/kostki-install
    echo "Instaluję usługi wewnątrz CT $id"
    pct exec "$id" -- bash /root/kostki-install/install.sh guest "$domain" "$proxy"
    echo "Konsola kontenera: pct enter $id"
}

configure() {
    domain=$(ask 'Domena HTTPS bez https:// np. gry.example.org' '')
    proxy=$(ask 'Adres IPv4 Nginxa widziany przez kontener' '')
}
validate() {
    [[ $domain =~ ^[a-z0-9][a-z0-9.-]*\.[a-z]{2,63}$ && $domain != *..* ]] || die 'Podaj domenę małymi literami'
    valid_lan "$proxy" || die 'Podaj prywatny IPv4 Nginxa'
}
guest() {
    [[ ! -d /etc/pve && ! -e /usr/bin/pveversion ]] || die 'Nie instaluj usług na hoście Proxmox'
    . /etc/os-release
    [[ $ID == debian && $VERSION_ID == 13 && $(uname -m) == x86_64 ]] || die 'Wymagany Debian 13 amd64'
    [[ ! -e /opt/kostki/current && ! -e /etc/systemd/system/kostki-master.service ]] || die 'Wykryto poprzednią instalację. Nie nadpisuję usług.'
    export DEBIAN_FRONTEND=noninteractive
    umask 022
    apt-get update
    apt-get install -y --no-install-recommends python3 python3-flask python3-waitress sudo curl openssh-client ca-certificates iproute2 \
      libx11-6 libxcursor1 libxinerama1 libxi6 libxrandr2 libgl1 libasound2t64 libfontconfig1 libpulse0 libxkbcommon0
    umask 077
    validate
    local ip version release pass
    ip=$(ip -4 route get "$proxy" | awk '{for(i=1;i<NF;i++) if($i=="src"){print $(i+1);exit}}')
    valid_lan "$ip" && [[ $ip != "$proxy" ]] || die 'Brak odrębnego IP LAN kontenera'
    for port in 8080 8787 8788; do
        [[ -z $(ss -lntH "sport = :$port") ]] || die "Zajęty port $port"
    done
    for user in kostki-panel kostki-master kostki-world; do
        id "$user" >/dev/null 2>&1 || useradd --system --user-group --no-create-home --shell /usr/sbin/nologin "$user"
    done
    install -d -m 755 /etc/kostki /opt/kostki /opt/kostki/releases /var/lib/kostki-updates
    for key in ip domain proxy; do
        printf '%s\n' "${!key}" >"/etc/kostki/$key"
        chmod 644 "/etc/kostki/$key"
    done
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
    systemctl enable --now kostki-master.service kostki-panel.service kostki-boot.service kostki-update.timer
    for attempt in {1..30}; do
        if curl -fs --max-time 2 --noproxy '*' "http://$ip:8787/v1/games" >/dev/null &&
           curl -fs --max-time 2 --noproxy '*' "http://127.0.0.1:8788/v1/games" >/dev/null &&
           [[ $(curl -s --max-time 2 --noproxy '*' -o /dev/null -w '%{http_code}' "http://$ip:8080/") == 403 ]]; then
            break
        fi
        sleep 1
    done
    curl -fsS --noproxy '*' "http://$ip:8787/v1/games"
    curl -fsS --noproxy '*' 'http://127.0.0.1:8788/v1/games'
    systemctl is-active --quiet kostki-panel.service
    [[ $(curl -sS --noproxy '*' -o /dev/null -w '%{http_code}' "http://$ip:8080/") == 403 ]] || die 'Błąd blokady bezpośredniego dostępu do panelu'
    echo
    printf 'Panel: https://%s\nNginx %s -> http://%s:8080\nLAN: %s:8787\nHasło administratora (zapisz teraz): %s\n' "$domain" "$proxy" "$ip" "$ip" "$pass"
    echo 'Zmiana hasła w kontenerze: kostki-admin password'
    echo 'Katalog działa bez gry. Aby uruchomić własny świat, dodaj eksport do /opt/kostki/game.'
    echo 'W istniejącym Nginxie zachowaj Host i nadpisz X-Kostki-IP wartością $http_cf_connecting_ip tylko od zaufanego cloudflared.'
}
if [[ -f SHA256SUMS ]]; then sha256sum --quiet -c SHA256SUMS; else die 'Brak sum kontrolnych'; fi
if [[ ${1:-} == guest ]]; then
    domain=$2; proxy=$3; guest
elif command -v pct >/dev/null && [[ -d /etc/pve ]]; then
    configure; validate; pve
else
    echo 'Instalacja bezpośrednio na osobnym Debianie 13.'
    configure; confirm; guest
fi
