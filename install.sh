#!/bin/bash
# Kostki Server. Verify this file against the SHA-256 printed in the release instructions.
# Parse the complete block before running a download via bash -c.
{
set -euo pipefail
umask 077
version=1.1.1
base="https://github.com/Kozik248/Kostki-Server/releases/download/v$version"
case "${1:-}" in
  --check) ;;
  '') [[ $EUID == 0 && -d /etc/pve ]] && command -v pct >/dev/null || {
          echo "Uruchom jako root na hoście Proxmox VE." >&2
          exit 1
      } ;;
  *) echo "Użycie: bash install.sh [--check]" >&2; exit 2 ;;
esac
for tool in curl ssh-keygen sha256sum tar; do
    command -v "$tool" >/dev/null || { echo "Brak $tool" >&2; exit 1; }
done
printf 'Kostki Server %s  |  Pobieranie i sprawdzanie podpisu…\n' "$version"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
echo 'kostki ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJd4w1avNE06psLN+4L1pIwkhg+INgkgCYHUScVvTnDf' >signers
for name in kostki-install.run kostki-install.run.sig; do
    curl -qfsSL --proto '=https' --proto-redir '=https' --retry 3 --connect-timeout 15 --max-time 180 --max-filesize 16777216 -o "$name" "$base/$name"
done
ssh-keygen -Y verify -f signers -I kostki -n "kostki-install-v$version" -s kostki-install.run.sig <kostki-install.run
bash ./kostki-install.run --check
if [[ ${1:-} != --check ]]; then
    bash ./kostki-install.run
fi
}
