"""Build the offline application bundle, the Proxmox installer and release manifest."""
import argparse
import io
import json
import hashlib
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path
from updater import ARCHIVE, FILES, TOOLS, TOOLS_ARCHIVE, digest, verify, version

HERE = Path(__file__).resolve().parent
STUB = r"""#!/bin/bash
set -Eeuo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export KOSTKI_PAYLOAD="$work/payload.tar"
tail -c @SIZE@ -- "$0" > "$KOSTKI_PAYLOAD"
printf '%s  %s\n' '@HASH@' "$KOSTKI_PAYLOAD" | sha256sum --quiet -c -
tar -xf "$KOSTKI_PAYLOAD" -C "$work"
if [[ ${1:-} == --check ]]; then
    cd "$work"
    sha256sum --quiet -c SHA256SUMS
    tar -tzf kostki-server.tar.gz >/dev/null
    echo "OK: kostki-install.run"
    exit 0
fi
bash "$work/install.sh" "$@"
exit 0
"""


def add(tar, name, data):
    entry = tarfile.TarInfo(name)
    entry.size = len(data)
    entry.mode = 0o755 if name.endswith(".sh") else 0o644
    tar.addfile(entry, io.BytesIO(data))


def normalized(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def build(out, key):
    out.mkdir(parents=True, exist_ok=True)
    number = (HERE / "VERSION").read_text().strip()
    version(number)
    archive = out / ARCHIVE
    with tarfile.open(archive, "w:gz", compresslevel=2) as tar:
        for name in FILES:
            add(tar, name, normalized((HERE.parent if name == "master.py" else HERE) / name))
    tools = out / TOOLS_ARCHIVE
    scripts = {name: normalized(HERE / name) for name in TOOLS}
    with tarfile.open(tools, "w:gz", compresslevel=2) as tar:
        for name, data in scripts.items():
            add(tar, name, data)
    manifest = out / "kostki.json"
    notes = json.loads((HERE / "changes.json").read_text(encoding="utf-8"))
    changes = notes["changes"]
    if (notes["version"] != number or not isinstance(changes, list) or not changes
            or not all(isinstance(item, str) and item.strip() for item in changes)):
        raise ValueError("Uzupełnij changes.json dla bieżącego wydania")
    raw = json.dumps(dict(format=1, version=number, sha256=digest(archive),
                          tools_sha256=digest(tools), changes=changes), ensure_ascii=False).encode("utf-8")
    if len(raw) > 16384:
        raise ValueError("Manifest wydania przekracza 16 KiB")
    manifest.write_bytes(raw)
    (out / "kostki.json.sig").unlink(missing_ok=True)
    for stale in ("kostki-install.run.sig", "publisher.pub", "install.sh"):
        (out / stale).unlink(missing_ok=True)
    scripts["install.sh"] = normalized(HERE / "install.sh")
    with tempfile.TemporaryDirectory(dir=out) as folder:
        if key:
            pub = subprocess.check_output(["ssh-keygen", "-y", "-f", str(key)]).split()
            if pub[0] != b"ssh-ed25519":
                raise ValueError("Wymagany klucz Ed25519")
            scripts["publisher.pub"] = b" ".join(pub[:2]) + b"\n"
            subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", "kostki-release", str(manifest)], check=True)
            signers = Path(folder) / "signers"
            signers.write_bytes(b"kostki " + scripts["publisher.pub"])
            verify(manifest, signers)
        payload = Path(folder) / "payload.tar"
        with tarfile.open(payload, "w") as tar:
            hashes = [digest(archive) + "  " + ARCHIVE]
            tar.add(archive, arcname=ARCHIVE)
            for name, data in scripts.items():
                add(tar, name, data)
                hashes.append(hashlib.sha256(data).hexdigest() + "  " + name)
            add(tar, "SHA256SUMS", ("\n".join(hashes) + "\n").encode())
        installer = out / "kostki-install.run"
        stub = STUB.replace("@SIZE@", str(payload.stat().st_size)).replace("@HASH@", digest(payload))
        with installer.open("wb") as file, payload.open("rb") as src:
            file.write(stub.encode("ascii"))
            shutil.copyfileobj(src, file, 1024**2)
    if key:
        namespace = "kostki-install-v" + number
        subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", namespace,
                        str(installer)], check=True)
        with tempfile.TemporaryDirectory(dir=out) as folder:
            signers = Path(folder) / "signers"
            signers.write_bytes(b"kostki " + scripts["publisher.pub"])
            with installer.open("rb") as src:
                subprocess.run(["ssh-keygen", "-Y", "verify", "-I", "kostki", "-n", namespace,
                                "-f", str(signers), "-s", str(installer) + ".sig"], stdin=src, check=True)
        (out / "publisher.pub").write_bytes(scripts["publisher.pub"])
        bootstrap = normalized(HERE.parent / "install.sh")
        if (b"version=" + number.encode("ascii") + b"\n" in bootstrap and
                b"kostki " + scripts["publisher.pub"].strip() + b"'" in bootstrap):
            (out / "install.sh").write_bytes(bootstrap)
        else:
            print("Pominięto install.sh. Sprawdź zgodność wersji i klucza w skrypcie.")
    checksum = digest(installer)
    (out / "kostki-install.sha256").write_bytes((checksum + "  " + installer.name + "\n").encode("ascii"))
    (out / "nginx.example.conf").write_bytes(normalized(HERE / "nginx.example.conf"))
    print(installer, checksum)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=Path("dist"))
    cli.add_argument("--sign-key", type=Path)
    args = cli.parse_args()
    build(args.out, args.sign_key)
