"""Kostki panel and public API gateway for the pre-existing Nginx proxy."""
import hmac
import http.client
import ipaddress
import json
import re
import secrets
import shutil
import subprocess
import threading
import tempfile
import time
from collections import deque
from datetime import timedelta
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

from flask import Flask, Response, abort, jsonify, render_template, request, session
from master import local
from werkzeug.security import check_password_hash

BASE = Path(__file__).resolve().parent
GAME = Path("/opt/kostki/game")
DATA = Path("/var/lib/kostki-panel")
ETC = Path("/etc/kostki")
PROGRESS = Path("/var/lib/kostki-updates/progress.json")
UNITS = ("master", "world", "update")
ACTIONS = ("start", "stop", "restart")
LOCK = threading.Lock()
FAILURES = deque(maxlen=12)
HTTP = build_opener(ProxyHandler({}))


RELEASE_URL = "https://github.com/Kozik248/Kostki-Server/releases/latest/download/"
RELEASE_LOCK = threading.Lock()
RELEASE_CACHE = {}
CHECK_INTERVAL = 900


def version_number(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", value):
        raise ValueError("Invalid version")
    return tuple(map(int, value.split(".")))


def read_release(signers):
    # The unprivileged panel fetches metadata only, never the application archives.
    with tempfile.TemporaryDirectory() as folder:
        manifest = Path(folder) / "kostki.json"
        signature = Path(folder) / "kostki.json.sig"
        for path in (manifest, signature):
            subprocess.run(["curl", "-q", "--proto", "=https", "--proto-redir", "=https",
                            "-fsSL", "--max-filesize", "16384", "--connect-timeout", "4",
                            "--max-time", "8", "-o", str(path), RELEASE_URL + path.name],
                           check=True, timeout=10, capture_output=True)
        raw = manifest.read_bytes()
        subprocess.run(["ssh-keygen", "-Y", "verify", "-I", "kostki", "-n", "kostki-release",
                        "-f", str(signers), "-s", str(signature)], input=raw,
                       capture_output=True, timeout=5, check=True)
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("format") != 1:
        raise ValueError("Invalid release metadata")
    version_number(data["version"])
    for key in ("sha256", "tools_sha256"):
        if not re.fullmatch("[0-9a-f]{64}", data[key]):
            raise ValueError("Missing package digest")
    changes = data.get("changes", [])
    if not isinstance(changes, list) or not all(isinstance(item, str) and item.strip() for item in changes):
        raise ValueError("Invalid release notes")
    return dict(latest=data["version"], changes=changes)


def release_status(force=False):
    installed = (BASE / "VERSION").read_text().strip()
    signers = ETC / "signers"
    result = dict(installed=installed, latest=None, changes=[], available=False, checked=None)
    if not signers.is_file():
        return dict(result, state="unsigned")
    if not RELEASE_LOCK.acquire(blocking=False):
        return dict(result, state="checking")
    try:
        try:
            key = signers.read_bytes()
            cached = RELEASE_CACHE.get("key") == key
            age = time.monotonic() - RELEASE_CACHE.get("at", 0)
            ttl = 30 if force or RELEASE_CACHE.get("failed") else CHECK_INTERVAL
            if not cached or age >= ttl:
                try:
                    details = read_release(signers)
                except subprocess.CalledProcessError as exc:
                    details = dict(state="invalid" if exc.cmd[0] == "ssh-keygen" else "offline")
                except (OSError, subprocess.TimeoutExpired):
                    details = dict(state="offline")
                except (ValueError, KeyError, TypeError):
                    details = dict(state="invalid")
                RELEASE_CACHE.update(key=key, details=details, at=time.monotonic(),
                                     checked=int(time.time()), failed="state" in details)
            result.update(RELEASE_CACHE["details"], checked=RELEASE_CACHE["checked"])
            if result["latest"]:
                result["available"] = version_number(result["latest"]) > version_number(installed)
                result["state"] = "available" if result["available"] else "current"
            return result
        except OSError:
            return dict(result, state="unsigned")
    finally:
        RELEASE_LOCK.release()


def run(*args):
    return subprocess.run(args, text=True, capture_output=True, timeout=12, check=False)


def unit_state(unit):
    result = run("systemctl", "show", "kostki-" + unit + ".service",
                 "-p", "ActiveState", "-p", "MemoryCurrent", "-p", "Result",
                 "-p", "ActiveEnterTimestamp", "-p", "NRestarts", "-p", "InvocationID")
    return dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)


def update_progress(service):
    # A oneshot service stays "activating" until the updater exits, even across panel restarts.
    state = service.get("ActiveState")
    if state not in ("activating", "active", "deactivating", "inactive", "failed"):
        raise RuntimeError("Nie można odczytać stanu aktualizatora.")
    running = state not in ("inactive", "failed")
    try:
        data = json.loads(PROGRESS.read_bytes())
        if not isinstance(data, dict) or not isinstance(data.get("id"), str):
            data = {}
    except (OSError, ValueError):
        data = {}
    run_id = service.get("InvocationID") or data.get("id")
    if running:
        if not data or data["id"] != run_id:
            return dict(id=run_id, phase="running", percent=None, message="Uruchamiam aktualizator…")
        if data.get("phase") in ("running", "rollback"):
            return data
        return dict(id=run_id, phase="running",
                    percent=99 if data.get("phase") in ("done", "current") else None,
                    message="Czekam na zakończenie usługi…")
    if state == "failed" and data.get("phase") == "failed":
        return data
    if state == "failed" or data.get("phase") in ("running", "rollback"):
        return dict(id=run_id, phase="failed", percent=None,
                    message="Aktualizacja przerwana. Sprawdź dziennik aktualizacji.")
    return data or dict(id=None, phase="idle", percent=None, message="")


def control(unit, action):
    allowed = units_allowed(unit)
    if action not in allowed:
        abort(400)
    result = run("sudo", "-n", "/usr/local/sbin/kostki-action", unit, action)
    if result.returncode:
        raise RuntimeError("Nie udało się wykonać polecenia. Sprawdź dziennik usługi.")
    return result.stdout[-24000:]


def units_allowed(unit):
    if unit == "update":
        return ("start", "logs")
    if unit in ("master", "world"):
        return (*ACTIONS, "logs")
    return ()


def read_config():
    return json.loads((DATA / "world.json").read_text(encoding="utf-8"))


def write_config(data, name="world"):
    path = DATA / (name + ".new")
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    path.chmod(0o644)
    path.replace(DATA / (name + ".json"))


def game_ready():
    return all((GAME / name).is_file() for name in ("Kostki.x86_64", "Kostki.pck"))


def network_config():
    path = DATA / "network.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    # Installations upgraded from 1.0 keep their original, root-owned settings.
    return {key: (ETC / key).read_text().strip() if (ETC / key).is_file() else ""
            for key in ("domain", "proxy")}


def private_ip(value):
    try:
        return local(value) and not value.startswith("127.")
    except (ValueError, TypeError):
        return False


def valid_domain(value):
    return (len(value) <= 253 and value.isascii() and
            re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", value))


def snapshot():
    ip = (ETC / "ip").read_text().strip()
    network = network_config()
    services = {key: unit_state(key) for key in UNITS}
    try:
        progress = update_progress(services["update"])
    except RuntimeError:
        progress = None
    games = []
    unavailable = []
    sources = {"LAN": f"http://{ip}:8787/v1/games", "HTTPS": "http://127.0.0.1:8788/v1/games"}
    for kind, url in sources.items():
        try:
            with HTTP.open(url, timeout=1.5) as res:
                games.extend(dict(row, kind=kind) for row in json.loads(res.read(65536))["games"])
        except (ValueError, KeyError, OSError, TypeError):
            unavailable.append(kind)
    disk = shutil.disk_usage(DATA)
    return dict(progress=progress, ip=ip, domain=network["domain"],
                services=services, games=games, unavailable=unavailable,
                proxy=network["proxy"], config=read_config(),
                disk=[disk.used, disk.total], version=(BASE / "VERSION").read_text().strip(),
                auto=(DATA / "auto").exists(), signed=(ETC / "signers").is_file(),
                world_ready=game_ready(),
                update=(Path("/var/lib/kostki-updates/status").read_text(encoding="utf-8")[:512]
                        if Path("/var/lib/kostki-updates/status").exists() else "Brak prób aktualizacji"))


def gateway():
    # Keep signing secrets and cookie policies separate even on concurrent requests.
    lan = create_app(lan=True)
    public = create_app()
    address = (ETC / "ip").read_text().strip() + ":8080"

    def dispatch(environ, start_response):
        app = lan if environ.get("HTTP_HOST") == address else public
        return app(environ, start_response)
    return dispatch


def session_key(lan):
    # Keep valid sessions across restarts, separated by transport and password generation.
    path = DATA / "session.key"
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=DATA, delete=False) as file:
            file.write(secrets.token_bytes(32))
        Path(file.name).replace(path)
    secret = path.read_bytes()
    if len(secret) != 32:
        raise ValueError("Invalid panel session key")
    context = b"lan:" if lan else b"https:"
    return hmac.digest(secret, context + (ETC / "password").read_bytes(), "sha256")


def create_app(lan=False):
    app = Flask(__name__)
    ip = (ETC / "ip").read_text().strip()
    app.config.update(SECRET_KEY=session_key(lan), SESSION_COOKIE_SECURE=not lan,
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
                      SESSION_COOKIE_NAME="kostki-lan" if lan else "__Host-kostki", PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
                      MAX_CONTENT_LENGTH=8192)

    @app.after_request
    def headers(response):
        response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"})
        return response

    @app.before_request
    def authorize():
        source = request.remote_addr
        host = request.headers.get("Host", "").lower()
        network = network_config()
        if lan:
            if host != ip + ":8080" or not private_ip(source):
                abort(403)
            if request.endpoint == "health" and source == ip:
                return
            # The 1.0 updater probes / from the container itself and expects 403.
            if source == ip or request.endpoint in ("games", "health"):
                abort(403)
            if any(name in request.headers for name in
                   ("X-Kostki-IP", "CF-Connecting-IP", "Forwarded", "X-Forwarded-For", "X-Real-IP")):
                abort(403)
        else:
            if (not network["domain"] or not network["proxy"] or source != network["proxy"]
                    or host != network["domain"] or request.endpoint == "health"):
                abort(403)
            if request.endpoint == "games":
                return
        if session and session.get("host") != host:
            session.clear()
        if request.method == "POST":
            expected = ("http://" if lan else "https://") + host
            if request.headers.get("Origin", expected) != expected:
                abort(403)
            token = request.headers.get("X-CSRF-Token", "")
            if not token or not token.isascii() or not hmac.compare_digest(token, session.get("csrf", "")):
                abort(403)
        if request.endpoint not in ("index", "login", "static"):
            if not session.get("admin") or time.time() > session.get("expires", 0):
                abort(401)

    @app.get("/health")
    def health():
        return jsonify(ok=True)

    @app.get("/")
    def index():
        if time.time() > session.get("expires", 0):
            session.clear()
        session["host"] = request.host.lower()
        return render_template("index.html", lan=lan, csrf=session.setdefault("csrf", secrets.token_hex(24)),
                               admin=session.get("admin", False), version=(BASE / "VERSION").read_text().strip())

    @app.route("/v1/games", methods=["GET", "POST"])
    @app.post("/v1/games/withdraw")
    def games():
        try:
            source = str(ipaddress.ip_address(request.headers.get("X-Kostki-IP", "")))
        except ValueError:
            return jsonify(error="Brak poprawnego nagłówka X-Kostki-IP."), 422
        if request.method == "POST" and request.mimetype != "application/json":
            abort(415)
        upstream = http.client.HTTPConnection("127.0.0.1", 8788, timeout=3)
        try:
            upstream.request(request.method, request.path, request.get_data(),
                             {"Content-Type": "application/json", "X-Kostki-IP": source})
            reply = upstream.getresponse()
            return Response(reply.read(65536), status=reply.status, content_type="application/json")
        except (OSError, http.client.HTTPException):
            return jsonify(error="Katalog niedostępny."), 503
        finally:
            upstream.close()

    @app.post("/login")
    def login():
        password = request.form.get("password", "")
        with LOCK:
            while FAILURES and FAILURES[0] < time.monotonic() - 300:
                FAILURES.popleft()
            if len(FAILURES) >= 12:
                return jsonify(error="Za dużo prób. Odczekaj pięć minut."), 429
            if not check_password_hash((ETC / "password").read_text().strip(), password):
                FAILURES.append(time.monotonic())
                return jsonify(error="Nieprawidłowe hasło."), 403
            FAILURES.clear()
        session.clear()
        session.permanent = True
        session.update(admin=True, host=request.host.lower(), expires=time.time() + 1800, csrf=secrets.token_hex(24))
        return jsonify(ok=True)

    @app.post("/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.route("/release", methods=["GET", "POST"])
    def release():
        return jsonify(release_status(force=request.method == "POST"))

    @app.get("/update-progress")
    def progress():
        try:
            return jsonify(update_progress(unit_state("update")))
        except (RuntimeError, subprocess.TimeoutExpired):
            return jsonify(error="Stan aktualizacji chwilowo niedostępny."), 503

    @app.get("/status")
    def status():
        return jsonify(snapshot())

    @app.post("/control/<unit>/<action>")
    def command(unit, action):
        with LOCK:
            if unit in ("master", "world") and action in ACTIONS and unit_state("update").get("ActiveState") == "activating":
                return jsonify(error="Trwa aktualizacja. Poczekaj na jej zakończenie."), 409
            previous = None
            if unit == "update" and action == "start":
                if not (ETC / "signers").is_file():
                    return jsonify(error="Dodaj klucz publiczny wydawcy w konsoli kontenera."), 409
                try:
                    progress = update_progress(unit_state("update"))
                except (RuntimeError, subprocess.TimeoutExpired):
                    return jsonify(error="Nie można sprawdzić stanu aktualizacji."), 503
                if progress["phase"] in ("running", "rollback"):
                    return jsonify(error="Aktualizacja już trwa."), 409
                previous = progress["id"]
            if unit == "world" and action in ("start", "restart") and not game_ready():
                return jsonify(error="Brak eksportu gry dla Linux."), 409
            try:
                output = control(unit, action)
            except (RuntimeError, subprocess.TimeoutExpired):
                return jsonify(error="Polecenie nie powiodło się. Sprawdź dziennik."), 503
        return jsonify(ok=True, output=output, previous=previous)

    @app.post("/network")
    def change_network():
        enabled = request.form.get("enabled")
        if enabled not in ("on", "off"):
            return jsonify(error="Wybierz tryb dostępu."), 400
        domain = request.form.get("domain", "").strip().lower()
        proxy = request.form.get("proxy", "").strip()
        if enabled == "on":
            if not valid_domain(domain):
                return jsonify(error="Podaj samą domenę, np. gry.example.org, bez protokołu i ścieżki."), 400
            if not private_ip(proxy) or proxy == ip:
                return jsonify(error="Wpisz prywatny adres IPv4 Nginxa, różny od adresu kontenera."), 400
        else:
            domain = proxy = ""
        with LOCK:
            old = network_config()
            world = read_config()
            if not domain and world.get("public"):
                write_config(dict(world, public=False))
            write_config(dict(domain=domain, proxy=proxy), "network")
        reconnect = not lan and old != dict(domain=domain, proxy=proxy)
        if reconnect:
            session.clear()
        return jsonify(ok=True, reconnect=reconnect, local_url="http://" + ip + ":8080",
                       domain=domain, proxy=proxy, restart=world.get("public", False) and old["domain"] != domain)

    @app.post("/settings")
    def settings():
        public = request.form.get("public") == "on"
        name = request.form.get("name", "").strip()
        port = request.form.get("port", "")
        interval = request.form.get("interval", "")
        if not (name.isprintable() and 1 <= len(name) <= 32 and not name.startswith("-")
                and port.isascii() and port.isdigit() and len(port) <= 5 and 1024 <= int(port) <= 65535
                and int(port) != 42068 and interval.isascii() and interval.isdigit()
                and len(interval) <= 4 and 1 <= int(interval) <= 1440):
            return jsonify(error="Sprawdź nazwę, port UDP i odstęp autozapisu."), 400
        with LOCK:
            if public and not network_config()["domain"]:
                return jsonify(error="Najpierw skonfiguruj domenę i Nginx w zakładce Sieć."), 400
            write_config(dict(name=name, port=int(port), interval=int(interval), public=public,
                              boot=request.form.get("boot") == "on"))
        return jsonify(ok=True)

    @app.post("/automatic")
    def automatic():
        with LOCK:
            if request.form.get("auto") == "on":
                if not (ETC / "signers").is_file():
                    return jsonify(error="Brak klucza wydawcy."), 409
                (DATA / "auto").touch()
            else:
                (DATA / "auto").unlink(missing_ok=True)
        return jsonify(ok=True)

    return app


if __name__ == "__main__":
    from waitress import serve
    serve(gateway(), host=(ETC / "ip").read_text().strip(), port=8080, threads=6,
          max_request_body_size=8192, connection_limit=100, channel_timeout=30)
