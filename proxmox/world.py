"""Launch exactly the packaged game with separate persistent state."""
import configparser
import json
import os
import sys
from pathlib import Path

from master import local

cfg = json.loads(Path("/var/lib/kostki-panel/world.json").read_text())
game = Path("/opt/kostki/game")
if not all((game / name).is_file() for name in ("Kostki.x86_64", "Kostki.pck")):
    sys.exit(1 if "--boot" in sys.argv else "Brak lokalnego eksportu gry")
if "--boot" in sys.argv:
    sys.exit(0 if cfg.get("boot") is True else 1)

ip = Path("/etc/kostki/ip").read_text().strip()
port, interval, name = cfg["port"], cfg["interval"], cfg["name"]
if not (local(ip) and type(port) is int and 1024 <= port <= 65535 and port != 42068
        and type(interval) is int and 1 <= interval <= 1440 and isinstance(name, str)
        and name.isprintable() and 1 <= len(name) <= 32 and not name.startswith("-")):
    sys.exit("Niepoprawna konfiguracja świata")

data = Path(os.environ["XDG_DATA_HOME"]) / "godot/app_userdata/Kostki"
data.mkdir(parents=True, exist_ok=True)
settings = configparser.ConfigParser(interpolation=None)
settings.read(data / "settings.cfg", encoding="utf-8")
if "Gameplay" not in settings:
    settings.add_section("Gameplay")
settings["Gameplay"]["autosave_minutes"] = str(interval)
with (data / "settings.cfg").open("w", encoding="utf-8") as file:
    settings.write(file, space_around_delimiters=False)
network = Path("/var/lib/kostki-panel/network.json")
if network.exists():
    domain = json.loads(network.read_text())["domain"]
else:
    legacy = Path("/etc/kostki/domain")
    domain = legacy.read_text().strip() if legacy.exists() else ""
target = "https://" + domain if cfg.get("public") and domain else ip + ":8787"
args = [str(game / "Kostki.x86_64"), "--headless", "--server", "--public", "--managed-updates", "--master", target,
        "--bind", ip, "--port", str(port), "--server-name", name, "--save-slot", "slot_1"]
if (data / "saves/auto_slot_1.save").exists():
    args.extend(["--load", "auto_slot_1"])
os.execv(args[0], args)
