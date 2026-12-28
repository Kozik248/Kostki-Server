#!/usr/bin/python3 -I
"""Local administrative operations. Never called by the web panel."""
import getpass
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from werkzeug.security import generate_password_hash

ETC = Path("/etc/kostki")


def save(name, value, private=False):
    with tempfile.NamedTemporaryFile(mode="w", dir=ETC, delete=False) as file:
        file.write(value + "\n")
    path = Path(file.name)
    if private:
        shutil.chown(path, group="kostki-panel")
    path.chmod(0o640 if private else 0o644)
    path.replace(ETC / name)


if __name__ == "__main__":
    if os.getuid() != 0:
        sys.exit("Uruchom w kontenerze jako root.")
    if sys.argv[1:] == ["password"]:
        if sys.stdin.isatty():
            password = getpass.getpass("Nowe hasło: ")
            if password != getpass.getpass("Powtórz hasło: "):
                sys.exit("Różne hasła.")
        else:
            password = sys.stdin.readline().rstrip("\n")
        if not 16 <= len(password) <= 256:
            sys.exit("Wymagane 16–256 znaków.")
        save("password", generate_password_hash(password), True)
        if subprocess.run(["systemctl", "is-active", "--quiet", "kostki-panel"]).returncode == 0:
            subprocess.run(["systemctl", "restart", "kostki-panel"], check=True)
    elif len(sys.argv) == 3 and sys.argv[1] == "trust":
        parts = Path(sys.argv[2]).read_text().split()
        if len(parts) < 2 or parts[0] != "ssh-ed25519" or not re.fullmatch("[A-Za-z0-9+/=]+", parts[1]):
            sys.exit("Wymagany klucz publiczny OpenSSH Ed25519.")
        key = " ".join(parts[:2])
        subprocess.run(["ssh-keygen", "-lf", "-"], input=key + "\n", text=True, check=True)
        save("signers", "kostki " + key)
    else:
        sys.exit("kostki-admin password | kostki-admin trust /root/wydawca.pub")
