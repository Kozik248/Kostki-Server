"""Distinct LAN and internet registries. The panel forwards public requests on loopback."""
import ipaddress
import threading
from pathlib import Path

from flask import Flask, jsonify, request
from waitress import serve

from master import PATH, Registry, local


def create_app(public):
    app = Flask(__name__, static_folder=None)
    app.json.ensure_ascii = False
    app.config["MAX_CONTENT_LENGTH"] = 1024
    registry = Registry()

    @app.after_request
    def no_cache(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route(PATH, methods=["GET", "POST"])
    @app.post(PATH + "/withdraw")
    def games():
        source = request.remote_addr
        if public:
            if source != "127.0.0.1":
                return "", 403
            source = request.headers.get("X-Kostki-IP", "")
        elif not local(source):
            return "", 403
        if request.method in ("GET", "HEAD"):
            return jsonify(games=registry.list_games(source))
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return "", 400
        try:
            if public:
                ip = ipaddress.IPv4Address(source)
                if not ip.is_global or ip.is_multicast:
                    return "", 422
                data["bind"] = source
                if type(data.get("port")) is not int or data["port"] < 1024:
                    return "", 422
            status = registry.update(source, data, request.path != PATH, public=public)
        except (ValueError, TypeError):
            return "", 422
        return jsonify(ok=status == 200), status

    return app


if __name__ == "__main__":
    ip = Path("/etc/kostki/ip").read_text().strip()
    if not local(ip):
        raise SystemExit("Expected LAN address")
    options = dict(threads=4, max_request_body_size=1024, connection_limit=80)
    threading.Thread(target=serve, args=(create_app(False),), kwargs=dict(options, host=ip, port=8787), daemon=True).start()
    serve(create_app(True), host="127.0.0.1", port=8788, **options)
