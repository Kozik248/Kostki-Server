#!/usr/bin/python3 -I
"""Root-owned update client. No repository URLs or commands from the dashboard."""
import hashlib
import json
import os
import re
import secrets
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


RUN_ID = os.environ.get("INVOCATION_ID") or secrets.token_hex(16)


def record(message, percent, phase="running"):
    # Keep the text file for the console client. Progress must never prevent recovery.
    try:
        path = STATUS.with_name("progress.json")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(id=RUN_ID, message=message, percent=percent, phase=phase)),
                       encoding="utf-8")
        tmp.chmod(0o644)
        tmp.replace(path)
    except OSError as exc:
        print(exc, file=sys.stderr)
    try:
        write_status(message)
    except OSError as exc:
        print(exc, file=sys.stderr)


def write_status(message):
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
    if not re.fullmatch("[0-9a-f]{64}", data.get("tools_sha256", "")):
        raise ValueError("Brak podpisanej sumy narzędzi")
    version(data["version"])
    return data


def unpack(archive, target, info):
    if digest(archive) != info["sha256"]:
        raise ValueError("Niezgodna suma wydania")
    unpack_files(archive, target, FILES)
    if (target / "VERSION").read_text().strip() != info["version"]:
        raise ValueError("Niezgodna wersja aplikacji")
    for path in target.glob("*.py"):
        compile(path.read_bytes(), str(path), "exec")


def unpack_files(archive, target, files):
    remaining = set(files)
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
    if remaining:
        raise ValueError("Niekompletne wydanie")
    # systemd runs the updater with UMask=0077. Services must traverse the release.
    target.chmod(0o755)


TOOLS_ARCHIVE = "kostki-tools.tar.gz"
TOOLS = {
    "updater.py": "/usr/local/sbin/kostki-updater",
    "admin.py": "/usr/local/sbin/kostki-admin",
    "action.sh": "/usr/local/sbin/kostki-action",
    "update.sh": "/usr/local/bin/kostki-update",
    **{"units/" + name: "/etc/systemd/system/" + name for name in (
        "kostki-boot.service", "kostki-master.service", "kostki-panel.service",
        "kostki-scheduled.service", "kostki-update.service", "kostki-update.timer",
        "kostki-world.service")},
}


def stage_tools(archive, target, info):
    if digest(archive) != info["tools_sha256"]:
        raise ValueError("Niezgodna suma narzędzi")
    unpack_files(archive, target, TOOLS)
    for name in TOOLS:
        path = target / name
        if name.endswith(".py"):
            compile(path.read_bytes(), name, "exec")
        if name.endswith(".sh"):
            subprocess.run(["bash", "-n", str(path)], check=True)


def atomic_copy(source, destination, mode):
    # Rename within one filesystem. The running updater keeps its old inode.
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        shutil.copyfile(source, temp)
        temp.chmod(mode)
        temp.replace(destination)
    finally:
        temp.unlink(missing_ok=True)


class ToolChanges:
    def __init__(self, stage):
        self.stage = stage
        self.undo = []
        self.units = False

    def apply(self):
        for name, path in TOOLS.items():
            src = self.stage / "tools" / name
            dst = Path(path)
            if dst.is_symlink() or (dst.exists() and not dst.is_file()):
                raise ValueError(f"Nieoczekiwany plik: {path}")
            mode = 0o644 if name.startswith("units/") else 0o755
            old = None
            if dst.exists():
                if name == "update.sh" and b"# Kostki console client." not in dst.read_bytes():
                    raise ValueError("Konflikt nazwy kostki-update")
                if digest(src) == digest(dst) and dst.stat().st_mode & 0o777 == mode:
                    continue
                old = self.stage / "backup" / name
                old.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, old)
            atomic_copy(src, dst, mode)
            self.undo.append((dst, old))
            self.units |= name.startswith("units/")
        if self.units:
            reload_units()

    def rollback(self):
        for dst, old in reversed(self.undo):
            if old is None:
                dst.unlink(missing_ok=True)
            else:
                atomic_copy(old, dst, old.stat().st_mode & 0o777)
        if self.units:
            reload_units()


def reload_units():
    subprocess.run(["systemctl", "daemon-reload"], check=True, timeout=60)
    if subprocess.run(["systemctl", "is-active", "--quiet", "kostki-update.timer"]).returncode == 0:
        subprocess.run(["systemctl", "restart", "kostki-update.timer"], check=True, timeout=30)


def state(unit):
    return subprocess.check_output(["systemctl", "show", "-p", "ActiveState", "--value",
                                    "kostki-" + unit + ".service"], text=True, timeout=5).strip()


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
        if status(ip + ":8080/health") != "200":
            continue
        if "master" not in units or (state("master") == "active" and
                all(status(host + "/v1/games") == "200" for host in (ip + ":8787", "127.0.0.1:8788"))):
            return True
    return False


WORLD_DATA = Path("/var/lib/kostki-world/data/godot/app_userdata/Kostki")


def world_io(operation, pid, token):
    """Run only as kostki-world. Never follow game-owned paths as root."""
    request = WORLD_DATA / "update.request"
    reply = WORLD_DATA / "update.reply"
    ready = WORLD_DATA / "update.ready"
    save = WORLD_DATA / "saves/auto_slot_1.save"

    def read(path):
        try:
            with path.open("rb") as file:
                return file.read(160).decode("ascii").strip()
        except FileNotFoundError:
            return ""

    if operation == "release":
        if read(request).split()[1:2] == [token]:
            request.unlink(missing_ok=True)
        return
    if operation == "before-start":
        if not save.is_file() or save.stat().st_size == 0:
            raise RuntimeError("Brak zapisu do wczytania. Nie uruchamiam pustego świata.")
        ready.unlink(missing_ok=True)
        return
    if operation == "ready":
        return read(ready) == pid + " auto_slot_1"
    if operation != "save":
        raise ValueError("Invalid world operation")
    if read(ready) not in (pid, pid + " auto_slot_1"):
        raise RuntimeError("Świat nie jest gotowy lub eksport gry nie obsługuje zapisu na żądanie.")
    previous = save.stat().st_ino if save.exists() else None
    deadline = time.monotonic() + 45
    message = f"{pid} {token} {int(time.time()) + 75}"
    with tempfile.NamedTemporaryFile(dir=WORLD_DATA, delete=False) as file:
        file.write(message.encode("ascii"))
    Path(file.name).replace(request)
    while time.monotonic() < deadline:
        response = read(reply)
        if response == "error " + message:
            raise RuntimeError("Gra zgłosiła błąd zapisu świata.")
        if response == "saved " + message:
            if not save.is_file() or save.stat().st_size == 0 or save.stat().st_ino == previous:
                raise RuntimeError("Brak nowego zapisu świata.")
            return
        time.sleep(0.25)
    raise TimeoutError("Gra nie potwierdziła zapisu. Świat nie został zatrzymany.")


def game_command(operation, pid="", token=""):
    result = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--world-io",
                             operation, pid, token], user="kostki-world", group="kostki-world",
                            extra_groups=[], cwd="/", capture_output=True, timeout=50 if operation == "save" else 5)
    if result.returncode == 2 and operation == "ready":
        return False
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip()[:200] or "Błąd komunikacji ze światem.")
    return True


def world_pid():
    pid = subprocess.check_output(["systemctl", "show", "kostki-world.service", "-p", "MainPID", "--value"],
                                  text=True, timeout=5).strip()
    if not pid.isdecimal() or int(pid) < 1:
        raise RuntimeError("Nie można ustalić procesu świata.")
    return pid


def world_service(action):
    subprocess.run(["systemctl", action, "kostki-world.service"], check=True, timeout=110)


def save_and_stop():
    pid = world_pid()
    token = secrets.token_hex(16)
    record("Zapisuję świat przed aktualizacją…", 52)
    try:
        game_command("save", pid, token)
        if world_pid() != pid or state("world") != "active":
            raise RuntimeError("Proces świata zmienił się podczas zapisu.")
        record("Zapis potwierdzony. Zatrzymuję świat…", 60)
        world_service("stop")
        if state("world") != "inactive":
            raise RuntimeError("Nie udało się zatrzymać świata.")
    finally:
        game_command("release", pid, token)


def start_saved_world(recovery=False):
    if recovery:
        record("Wznawiam świat po wycofaniu zmian…", None, "rollback")
    else:
        record("Uruchamiam świat z zapisu…", 94)
    game_command("before-start")
    world_service("start")
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        status = state("world")
        if status == "activating":
            time.sleep(0.5)
            continue
        if status != "active":
            break
        pid = world_pid()
        if game_command("ready", pid) and state("world") == "active" and world_pid() == pid:
            return
        time.sleep(0.5)
    raise RuntimeError("Gra nie potwierdziła wczytania zapisu.")


def deploy(stage, dest, previous, tools=None):
    units = ["panel"]
    if state("master") == "active":
        units.append("master")
    initial = state("world")
    if initial not in ("active", "inactive", "failed"):
        raise RuntimeError("Świat zmienia stan. Ponów aktualizację później.")
    running = initial == "active"
    # Stage and validate everything before interrupting a live session.
    (stage / "app").rename(dest)
    switched = False
    started = False
    try:
        if running:
            save_and_stop()
        elif state("world") not in ("inactive", "failed"):
            raise RuntimeError("Świat został włączony podczas aktualizacji.")
        record("Instaluję narzędzia i przełączam wersję serwera…", 68)
        if tools:
            tools.apply()
        switch(dest)
        switched = True
        record("Uruchamiam ponownie panel i aktywne usługi…", 78)
        restart(units)
        record("Sprawdzam działanie usług po restarcie…", 86)
        if not healthy(units):
            raise RuntimeError("Usługi nie przeszły testów")
        if running:
            started = True
            start_saved_world()
    except Exception:
        record("Wycofuję zmiany po błędzie aktualizacji…", None, "rollback")
        try:
            if switched:
                try:
                    if started:
                        world_service("stop")
                finally:
                    switch(previous)
                    try:
                        if tools:
                            tools.rollback()
                    finally:
                        restart(units)
            elif tools:
                tools.rollback()
        finally:
            if CURRENT.resolve() == previous:
                try:
                    if running and state("world") in ("inactive", "failed"):
                        start_saved_world(recovery=True)
                finally:
                    dest.rename(stage / "rejected")
        raise
    return running


def main():
    record("Przygotowuję aktualizację…", 2)
    if not SIGNERS.is_file():
        raise ValueError("Brak klucza wydawcy")
    previous = CURRENT.resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=RELEASES) as folder:
        stage = Path(folder)
        record("Pobieram informacje o wydaniu i podpis…", 6)
        manifest = stage / "kostki.json"
        fetch(manifest)
        fetch(stage / "kostki.json.sig")
        record("Sprawdzam podpis wydawcy i numer wersji…", 12)
        info = verify(manifest, SIGNERS)
        number = info["version"]
        if version(number) <= version((previous / "VERSION").read_text().strip()):
            return record("Brak nowszego wydania.", 100, "current")
        if shutil.disk_usage(stage).free < 128 * 1024**2:
            raise OSError("Wymagane 128 MiB wolnego miejsca")
        record("Pobieram serwer w wersji " + number + "…", 20)
        fetch(stage / ARCHIVE, 16 * 1024**2)
        record("Sprawdzam sumę kontrolną i rozpakowuję serwer…", 31)
        unpack(stage / ARCHIVE, stage / "app", info)
        record("Pobieram narzędzia administracyjne…", 38)
        fetch(stage / TOOLS_ARCHIVE, 16 * 1024**2)
        record("Sprawdzam narzędzia i przygotowuję instalację…", 46)
        stage_tools(stage / TOOLS_ARCHIVE, stage / "tools", info)
        dest = RELEASES / number
        restored = deploy(stage, dest, previous, ToolChanges(stage))
        record("Porządkuję poprzednie wydania…", 98)
        for old in RELEASES.iterdir():
            if old not in (dest, previous) and re.fullmatch(r"\d+\.\d+\.\d+", old.name):
                try:
                    shutil.rmtree(old)
                except OSError as exc:
                    print(exc, file=sys.stderr)
        record("Zainstalowano " + number + (". Świat wznowiony z zapisu." if restored else ""), 100, "done")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--world-io"]:
        if os.getuid() == 0 or len(sys.argv) != 5:
            sys.exit("Invalid world helper invocation")
        try:
            if world_io(*sys.argv[2:]) is False:
                sys.exit(2)
        except Exception as exc:
            sys.exit(str(exc))
        sys.exit(0)
    try:
        main()
    except Exception as exc:
        record("Błąd aktualizacji. Sprawdź dziennik. " + str(exc)[:240], None, "failed")
        sys.exit(1)
