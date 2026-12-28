"""Kostki: temporary game listings for a trusted IPv4 LAN."""
import argparse
import ipaddress
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TTL = 45
MAX_GAMES = 128
PATH = "/v1/games"
NETWORKS = [ipaddress.ip_network(cidr) for cidr in
            ("127.0.0.0/8", "192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")]


def local(address):
    ip = ipaddress.IPv4Address(address)
    return any(ip in network for network in NETWORKS)


class Registry:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.entries = {}
        self.lock = threading.Lock()

    def expire(self):
        now = self.clock()
        for key in [key for key, (_, _, until) in self.entries.items() if until <= now]:
            del self.entries[key]

    def list_games(self, source):
        with self.lock:
            self.expire()
            return [game for game, _, _ in self.entries.values()
                    if source == "127.0.0.1" or not game["address"].startswith("127.")]

    def update(self, source, data, withdraw=False, *, public=False):
        if not isinstance(data, dict):
            raise ValueError
        port, token = data.get("port"), data.get("token")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError
        if not isinstance(token, str) or not re.fullmatch("[a-f0-9]{32}", token):
            raise ValueError
        bind = data.get("bind")
        if not isinstance(bind, str):
            raise ValueError
        address = str(ipaddress.IPv4Address(bind))
        # Never let remote clients list an unrelated machine.
        if address == "0.0.0.0":
            address = source
        # A loopback-only master and game can share a PC but bind different interfaces.
        if public:
            ip = ipaddress.IPv4Address(address)
            if address != source or not ip.is_global or ip.is_multicast:
                return 422
        elif not local(address) or (address != source and source != "127.0.0.1"):
            return 422
        key = (address, port)
        with self.lock:
            self.expire()
            current = self.entries.get(key)
            if current and current[1] != token:
                return 409
            if withdraw:
                self.entries.pop(key, None)
                return 200
            name, players = data.get("name"), data.get("players")
            if not isinstance(name, str) or not name.strip() or len(name) > 48 or not name.isprintable():
                raise ValueError
            if type(players) is not int or not 0 <= players <= 256:
                raise ValueError
            if not current and len(self.entries) >= MAX_GAMES:
                return 503
            if public and not current and sum(key_ip == source for key_ip, _ in self.entries) >= 8:
                return 429
            game = dict(name=name.strip(), address=address, port=port, players=players)
            self.entries[key] = (game, token, self.clock() + TTL)
            return 200


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def reply(self, status, value=None):
        body = json.dumps(value if value is not None else {"ok": status == 200},
                          ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != PATH:
            return self.reply(404)
        games = self.server.registry.list_games(self.client_address[0])
        self.reply(200, {"games": games})

    def do_POST(self):
        if self.path not in (PATH, PATH + "/withdraw"):
            return self.reply(404)
        if self.headers.get_content_type() != "application/json":
            return self.reply(415)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1024:
                return self.reply(413)
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            status = self.server.registry.update(self.client_address[0], data, self.path != PATH)
        except (ValueError, RecursionError):
            status = 400
        self.reply(status)


class Master(ThreadingHTTPServer):
    def __init__(self, endpoint):
        super().__init__(endpoint, Handler)
        self.registry = Registry()
        self.capacity = threading.BoundedSemaphore(32)

    def process_request(self, request, client_address):
        if self.capacity.acquire(blocking=False):
            super().process_request(request, client_address)
        else:
            self.shutdown_request(request)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.capacity.release()

    def verify_request(self, request, client_address):
        return local(client_address[0])

    def service_actions(self):
        with self.registry.lock:
            self.registry.expire()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1", type=ipaddress.IPv4Address)
    parser.add_argument("--port", default=8787, type=int)
    args = parser.parse_args()
    if not local(args.bind) or not 1 <= args.port <= 65535:
        parser.error("Use a local IPv4 address and port 1..65535")
    with Master((str(args.bind), args.port)) as server:
        print(f"Kostki | http://{args.bind}:{args.port}{PATH}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
