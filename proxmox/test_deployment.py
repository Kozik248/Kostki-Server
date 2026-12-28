"""Run with the repository root and proxmox on PYTHONPATH."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from werkzeug.security import generate_password_hash

import build
import catalog
import panel
import updater

DOMAIN = "https://gry.example.org"
PROXY = {"REMOTE_ADDR": "192.168.1.20"}
GAME = dict(bind="9.9.9.9", name="Gród", players=2, port=42069, token="a" * 32)


class DashboardTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name)
        for key in ["ETC", "DATA"]:
            self.enterContext(patch.object(panel, key, base))
        for name, value in dict(domain="gry.example.org", proxy=PROXY["REMOTE_ADDR"],
                                password=generate_password_hash("test"), ip="192.168.1.50").items():
            (base / name).write_text(value)
        panel.FAILURES.clear()
        self.web = panel.create_app().test_client()

    def request(self, path, **kwargs):
        return self.web.open(path, base_url=DOMAIN, environ_overrides=PROXY, **kwargs)

    def form(self, url, **data):
        token = re.search(rb'name="csrf" content="(.*?)"', self.request("/").data)[1].decode()
        return self.request(url, method="POST", headers={"X-CSRF-Token": token}, data=data)

    def test_proxy_auth_and_actions(self):
        self.assertEqual(self.web.get("/", base_url=DOMAIN).status_code, 403)
        self.assertEqual(self.web.get("/", base_url="https://invalid.org", environ_overrides=PROXY).status_code, 403)
        self.assertEqual(self.request("/status").status_code, 401)
        self.assertEqual(self.request("/login", method="POST", data={"password": "test"}).status_code, 403)
        self.assertEqual(self.form("/login", password="no").status_code, 403)
        res = self.form("/login", password="test")
        self.assertEqual(res.status_code, 200)
        for attr in ("HttpOnly", "Secure", "SameSite=Strict"):
            self.assertIn(attr, res.headers["Set-Cookie"])
        self.assertIn(b'worldForm', self.request("/").data)
        self.assertEqual(self.form("/control/panel/restart").status_code, 400)
        self.assertEqual(self.form("/control/update/stop").status_code, 400)
        self.assertEqual(self.form("/automatic", auto="on").status_code, 409)
        self.assertEqual(self.form("/settings", name="Test", port=42068, interval=1).status_code, 400)
        self.assertEqual(self.form("/settings", name="Łąka", port=42069, interval=7, public="on").status_code, 200)
        self.assertEqual(panel.read_config(), dict(name="Łąka", port=42069, interval=7, public=True, boot=False))
        self.assertEqual(self.form("/logout").status_code, 200)
        self.assertEqual(self.request("/status").status_code, 401)

    def test_forwarded_address(self):
        self.assertEqual(self.request("/v1/games", headers={"X-Forwarded-For": "1.1.1.1"}).status_code, 422)
        with patch("panel.http.client.HTTPConnection") as connector:
            response = connector.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b"{}"
            res = self.request("/v1/games", method="POST", json=GAME,
                               headers={"X-Kostki-IP": "8.8.8.8", "X-Forwarded-For": "1.1.1.1"})
            self.assertEqual(res.status_code, 200)
            self.assertEqual(connector.return_value.request.call_args.args[3]["X-Kostki-IP"], "8.8.8.8")

    def test_isolated_lists(self):
        public = catalog.create_app(True).test_client()
        lan = catalog.create_app(False).test_client()
        uri = "/v1/games"
        for address in ("127.0.0.1", "10.0.0.1", "100.64.1.2", "::1", "192.168.1.23", "224.1.2.3"):
            self.assertEqual(public.post(uri, json=GAME, headers={"X-Kostki-IP": address}).status_code, 422)
        headers = {"X-Kostki-IP": "8.8.8.8"}
        self.assertEqual(public.post(uri, json=GAME, headers=headers, environ_overrides=PROXY).status_code, 403)
        self.assertEqual(public.post(uri, json=GAME, headers=headers).status_code, 200)
        self.assertEqual(public.get(uri).json["games"][0]["address"], "8.8.8.8")
        self.assertEqual(lan.get(uri).json["games"], [])
        self.assertEqual(public.post(uri + "/withdraw", headers=headers, json=GAME).status_code, 200)
        self.assertEqual(public.get(uri).json["games"], [])


class ReleaseTests(unittest.TestCase):
    def test_signed_build(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            out = root / "dist"
            key = root / "test"
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
            build.build(out, key)
            trust = root / "allowed"
            trust.write_bytes(b"kostki " + key.with_suffix(".pub").read_bytes())
            manifest = out / "kostki.json"
            info = updater.verify(manifest, trust)
            archive = out / updater.ARCHIVE
            updater.unpack(archive, root / "app", info)
            self.assertFalse(any(f.suffix in (".pck", ".x86_64", ".gd", ".tscn") for f in (root / "app").rglob("*")))
            installer = out / "kostki-install.run"
            verify = ["ssh-keygen", "-Y", "verify", "-I", "kostki", "-n",
                      "kostki-install-v" + info["version"], "-f", str(trust),
                      "-s", str(installer) + ".sig"]
            subprocess.run(verify, input=installer.read_bytes(), check=True)
            self.assertNotEqual(subprocess.run(verify, input=installer.read_bytes() + b"!").returncode, 0)
            self.assertFalse((out / "install.sh").exists(), "Do not ship the official bootstrap with a test key")
            archive.write_bytes(b"wrong")
            with self.assertRaises(ValueError):
                updater.unpack(archive, root / "bad", info)
            manifest.write_bytes(b"{}")
            with self.assertRaises(subprocess.CalledProcessError):
                updater.verify(manifest, trust)


if __name__ == "__main__":
    unittest.main()
