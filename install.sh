#!/bin/bash
# Kostki Server. Verify this file against the SHA-256 printed in the release instructions.
# Parse the complete block before running a download via bash -c.
{
set -euo pipefail
umask 077
version=1.4.0
base="https://github.com/Kozik248/Kostki-Server/releases/download/v$version"
case "${1:-}" in
  --check) ;;
  --enable-update)
      [[ $EUID == 0 && ! -d /etc/pve && ! -e /usr/bin/pveversion &&
         -s /opt/kostki/current/VERSION && -x /usr/local/sbin/kostki-updater &&
         -s /etc/kostki/signers ]] || {
          echo "Run as root inside an existing Kostki Server container." >&2
          exit 1
      } ;;
  '') [[ $EUID == 0 && -d /etc/pve ]] && command -v pct >/dev/null || {
          echo "Run as root on a Proxmox VE host." >&2
          exit 1
      } ;;
  *) echo "Usage: bash install.sh [--check|--enable-update]" >&2; exit 2 ;;
esac
for tool in curl ssh-keygen sha256sum tar; do
    command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
printf '  ⏳  Downloading and verifying Kostki Server %s...\n' "$version"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
echo 'kostki ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJd4w1avNE06psLN+4L1pIwkhg+INgkgCYHUScVvTnDf' >signers
for name in kostki-install.run kostki-install.run.sig; do
    curl -qfsSL --proto '=https' --proto-redir '=https' --retry 3 --connect-timeout 15 --max-time 180 --max-filesize 16777216 -o "$name" "$base/$name"
done
trust=signers
if [[ ${1:-} == --enable-update ]]; then trust=/etc/kostki/signers; fi
ssh-keygen -Y verify -f "$trust" -I kostki -n "kostki-install-v$version" -s kostki-install.run.sig <kostki-install.run
bash ./kostki-install.run --check
case "${1:-}" in
  --enable-update) bash ./kostki-install.run --enable-update ;;
  '') bash ./kostki-install.run ;;
esac
}
