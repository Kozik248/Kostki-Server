#!/usr/bin/python3 -I
"""Root-owned update client. No repository URLs or commands from the dashboard."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path("/opt/kostki")
CURRENT = ROOT / "current"
RELEASES = ROOT / "releases"
SIGNERS = Path("/etc/kostki/signers")
STATUS = Path("/var/lib/kostki-updates/status")
URL = "https://github.com/Kozik248/Kostki-Server/releases/latest/download/"
FILES = ("VERSION", "master.py", "world.py", "panel.py", "catalog.py", "templates/index.html",
         "static/panel.js", "static/panel.css")
ARCHIVE = "kostki-server.tar.gz"


def record(message):
    print(message, flush=True)
    tmp = STATUS.with_suffix(".new")
    tmp.write_text(datetime.now().strftime("%Y-%m-%d %H:%M  ") + message, encoding="utf-8")
    tmp.chmod(0o644)
    tmp.replace(STATUS)


def fetch(path, limit=16384):
    subprocess.run(["curl", "-q", "--proto", "=https", "--proto-redir", "=https", "-fsSL",
                    "--max-filesize", str(limit), "--connect-timeout", "15", "--max-time", "600",
                    "-o", str(path), URL + path.name], check=True)


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", value):
        raise ValueError("Błędna wersja")
    return tuple(map(int, value.split(".")))


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def verify(manifest, signers):
    raw = manifest.read_bytes()
    subprocess.run(["ssh-keygen", "-Y", "verify", "-I", "kostki", "-n", "kostki-release",
                    "-f", str(signers), "-s", str(manifest) + ".sig"], input=raw, check=True)
    data = json.loads(raw)
    if data["format"] != 1 or not re.fullmatch("[0-9a-f]{64}", data["sha256"]):
        raise ValueError("Nieznany format wydania")
    version(data["version"])
    return data


def unpack(archive, target, info):
    if digest(archive) != info["sha256"]:
        raise ValueError("Niezgodna suma wydania")
    remaining = set(FILES)
    budget = 32 * 1024**2
    target.mkdir(mode=0o755)
    with tarfile.open(archive, "r|gz") as tar:
        for item in tar:
            if item.name not in remaining or not item.isreg() or not 0 < item.size <= budget:
                raise ValueError("Niepoprawna zawartość paczki")
            remaining.remove(item.name)
            budget -= item.size
            path = target / item.name
            path.parent.mkdir(exist_ok=True)
            path.parent.chmod(0o755)
            with tar.extractfile(item) as src, path.open("xb") as dest:
                shutil.copyfileobj(src, dest, length=1024**2)
            path.chmod(0o644)
    if remaining or (target / "VERSION").read_text().strip() != info["version"]:
        raise ValueError("Niekompletne wydanie")
    for path in target.glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")


def state(unit):
    return subprocess.check_output(["systemctl", "show", "-p", "ActiveState", "--value",
                                    "kostki-" + unit + ".service"], text=True).strip()


def switch(path):
    tmp = ROOT / "next"
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(path, target_is_directory=True)
    tmp.replace(CURRENT)


def restart(units):
    subprocess.run(["systemctl", "restart", *["kostki-" + name for name in units]], check=True, timeout=100)


def healthy(units):
    ip = Path("/etc/kostki/ip").read_text().strip()
    for _ in range(12):
        time.sleep(1)
        if state("panel") != "active":
            continue
        def status(url):
            return subprocess.run(["curl", "-qs", "-o", "/dev/null", "-w", "%{http_code}",
                                   "--noproxy", "*", "--max-time", "2", "http://" + url],
                                  capture_output=True, text=True).stdout
        if status(ip + ":8080/") != "403":  # supplied Host is deliberately not the public domain
            continue
        if "master" not in units or (state("master") == "active" and
                all(status(host + "/v1/games") == "200" for host in (ip + ":8787", "127.0.0.1:8788"))):
            return True
    return False


def main():
    if not SIGNERS.is_file():
        raise ValueError("Brak klucza wydawcy")
    previous = CURRENT.resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=RELEASES) as folder:
        stage = Path(folder)
        record("Sprawdzam podpis wydania…")
        manifest = stage / "kostki.json"
        fetch(manifest)
        fetch(stage / "kostki.json.sig")
        info = verify(manifest, SIGNERS)
        number = info["version"]
        if version(number) <= version((previous / "VERSION").read_text().strip()):
            return record("Brak nowszego wydania.")
        if state("world") not in ("inactive", "failed"):
            return record("Dostępna wersja " + number + ". Zatrzymaj świat i ponów lub poczekaj na następny termin.")
        if shutil.disk_usage(stage).free < 128 * 1024**2:
            raise OSError("Wymagane 128 MiB wolnego miejsca")
        record("Pobieram wersję " + number)
        fetch(stage / ARCHIVE, 16 * 1024**2)
        unpack(stage / ARCHIVE, stage / "app", info)
        if state("world") not in ("inactive", "failed"):
            return record("Świat jest uruchomiony. Odłożono instalację.")
        units = ["panel"]
        if state("master") == "active":
            units.append("master")
        dest = RELEASES / number
        (stage / "app").rename(dest)
        switch(dest)
        try:
            restart(units)
            if not healthy(units):
                raise RuntimeError("Usługi nie przeszły testów")
        except Exception:
            switch(previous)
            restart(units)
            dest.rename(stage / "rejected")
            raise
        record("Zainstalowano " + number)
        for old in RELEASES.iterdir():
            if old not in (dest, previous) and re.fullmatch(r"\d+\.\d+\.\d+", old.name):
                shutil.rmtree(old)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        record("Błąd aktualizacji. Sprawdź dziennik. " + str(exc)[:240])
        sys.exit(1)
