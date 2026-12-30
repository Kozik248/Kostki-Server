"""Run with the repository root and proxmox on PYTHONPATH."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from werkzeug.security import generate_password_hash
from werkzeug.test import Client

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

    def test_progress_across_panel_restart(self):
        self.assertEqual(self.request("/update-progress").status_code, 401)
        self.assertEqual(self.form("/login", password="test").status_code, 200)
        self.assertNotEqual(panel.session_key(True), panel.session_key(False))
        # Keep the browser cookie jar and restart the panel.
        self.web.application = panel.create_app()
        self.assertEqual(self.request("/release").status_code, 200)
        (panel.ETC / "password").write_text(generate_password_hash("changed"))
        self.web.application = panel.create_app()
        self.assertEqual(self.request("/update-progress").status_code, 401)

    def test_progress_run_id_and_final_result(self):
        self.assertEqual(self.form("/login", password="test").status_code, 200)
        (panel.ETC / "signers").write_text("test")
        service = dict(ActiveState="inactive")
        with patch.object(panel, "PROGRESS", panel.ETC / "progress.json"), \
                patch.object(updater, "STATUS", panel.ETC / "status"), \
                patch.object(panel, "unit_state", return_value=service), \
                patch.object(panel, "control", return_value="") as control:
            def progress():
                return self.request("/update-progress").json
            self.assertEqual(progress()["phase"], "idle")
            with patch.object(updater, "RUN_ID", "old"):
                updater.record("Brak nowszego wydania.", 100, "current")
            self.assertEqual(progress()["phase"], "current")
            self.assertEqual(self.form("/control/update/start").json["previous"], "old")
            service.update(ActiveState="activating", InvocationID=updater.RUN_ID)
            self.assertIsNone(progress()["percent"])
            self.assertEqual(self.form("/control/update/start").status_code, 409)
            control.assert_called_once_with("update", "start")
            updater.record("Restart usług", 78)
            self.assertEqual(progress()["percent"], 78)
            self.assertEqual(progress()["message"], "Restart usług")
            updater.record("Zainstalowano 1.4.0", 100, "done")
            self.assertEqual(progress()["percent"], 99)
            service.update(ActiveState="inactive")
            self.assertEqual(progress()["phase"], "done")
            self.assertEqual(progress()["percent"], 100)
            self.assertIn("Zainstalowano 1.4.0", updater.STATUS.read_text(encoding="utf-8"))
            service.update(ActiveState="activating")
            updater.record("Wycofuję zmiany", None, "rollback")
            self.assertEqual(progress()["phase"], "rollback")
            service.update(ActiveState="failed")
            self.assertEqual(progress()["phase"], "failed")
            self.assertIsNone(progress()["percent"])
            service.update(ActiveState="inactive")
            self.assertEqual(progress()["phase"], "failed")
            service.clear()
            self.assertEqual(self.request("/update-progress").status_code, 503)

    def test_release_metadata_only(self):
        self.assertEqual(self.request("/release").status_code, 401)
        self.assertEqual(self.form("/login", password="test").status_code, 200)
        self.assertEqual(self.request("/release", method="POST").status_code, 403)
        self.assertEqual(self.request("/release").json["state"], "unsigned")
        (panel.ETC / "signers").write_text("test")
        with patch.object(panel, "RELEASE_CACHE", {}), patch.object(panel, "read_release") as read, \
                patch.object(panel, "control") as control:
            read.return_value = dict(latest="1.10.0", changes=["Zmiana"])
            with patch.object(panel, "BASE", panel.ETC):
                (panel.ETC / "VERSION").write_text("1.9.9")
                result = self.request("/release").json
                self.assertEqual(result["state"], "available")
                self.assertEqual(result["changes"], ["Zmiana"])
                self.assertTrue(result["available"])
                self.assertEqual(result["installed"], "1.9.9")
                self.assertEqual(self.request("/release").json, result)
                (panel.ETC / "VERSION").write_text("1.10.0")
                self.assertEqual(self.request("/release").json["state"], "current")
                read.assert_called_once()
                panel.RELEASE_CACHE["at"] -= 31
                self.assertEqual(self.form("/release").json["state"], "current")
                self.assertEqual(read.call_count, 2)
                (panel.ETC / "signers").write_text("changed")
                read.side_effect = subprocess.CalledProcessError(1, ["ssh-keygen"])
                result = self.request("/release").json
                self.assertEqual(result["state"], "invalid")
                self.assertEqual(result["changes"], [])
                self.assertFalse(result["available"])
                panel.RELEASE_CACHE.clear()
                read.side_effect = subprocess.TimeoutExpired("curl", 8)
                self.assertEqual(self.request("/release").json["state"], "offline")
                with panel.RELEASE_LOCK:
                    self.assertEqual(self.request("/release").json["state"], "checking")
            control.assert_not_called()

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

    def test_local_setup_and_migration(self):
        for name in ("domain", "proxy"):
            (panel.ETC / name).unlink()
        panel.write_config(dict(name="Test", public=False, boot=False, interval=5, port=42069))
        client = Client(panel.gateway())
        ip = "192.168.1.50"
        address = "http://" + ip + ":8080"
        remote = "192.168.1.5"

        def get(path="/", source=remote, url=address, **kwargs):
            return client.open(path, base_url=url, environ_overrides={"REMOTE_ADDR": source}, **kwargs)

        def post(path, **data):
            token = re.search(rb'name="csrf" content="(.*?)"', get().data)[1].decode()
            return get(path, method="POST", headers={"X-CSRF-Token": token, "Origin": address}, data=data)

        self.assertEqual(get(source=ip).status_code, 403)  # 1.0 updater
        self.assertEqual(get("/health", source=ip).status_code, 200)
        self.assertEqual(get("/health").status_code, 403)
        self.assertEqual(get(source="8.8.8.8").status_code, 403)
        self.assertEqual(get(headers={"X-Kostki-IP": "8.8.8.8"}).status_code, 403)
        self.assertEqual(get(url="http://example.org:8080").status_code, 403)
        self.assertEqual(get("/v1/games").status_code, 403)
        self.assertEqual(self.request("/").status_code, 403)
        self.assertEqual(get("/status").status_code, 401)
        self.assertEqual(post("/network", enabled="off").status_code, 401)
        login = post("/login", password="test")
        self.assertEqual(login.status_code, 200)
        cookie = login.headers["Set-Cookie"]
        self.assertIn("kostki-lan=", cookie)
        self.assertNotIn("Secure", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn(b'networkForm', get().data)
        self.assertEqual(get("/network", method="POST", data={"enabled": "off"}).status_code, 403)
        self.assertEqual(post("/settings", name="Test", interval=5, port=42069, public="on").status_code, 400)
        for domain, proxy in (("bad..example.org", remote), ("https://wrong.org", remote),
                              ("gry.example.org", ip), ("gry.example.org", "1.1.1.1"),
                              ("gry.example.org", "127.0.0.1"), ("", remote)):
            self.assertEqual(post("/network", enabled="on", domain=domain, proxy=proxy).status_code, 400)
        self.assertEqual(panel.network_config(), dict(domain="", proxy=""))
        proxy = PROXY["REMOTE_ADDR"]
        res = post("/network", enabled="on", domain="GRY.example.org", proxy=proxy)
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json["reconnect"])
        self.assertEqual(panel.network_config(), dict(domain="gry.example.org", proxy=proxy))
        self.assertEqual(get(source=proxy, url=DOMAIN).status_code, 200)
        self.assertEqual(get(source=remote, url=DOMAIN).status_code, 403)
        self.assertEqual(get("/status", source=proxy, url=DOMAIN).status_code, 401)
        self.assertEqual(post("/settings", name="Test", interval=5, port=42069, public="on").status_code, 200)
        self.assertEqual(post("/network", enabled="off").status_code, 200)
        self.assertFalse(panel.read_config()["public"])
        self.assertEqual(get(source=proxy, url=DOMAIN).status_code, 403)
        self.assertIn(b'networkForm', get().data)

    def test_legacy_settings_and_explicit_disable(self):
        panel.write_config(dict(name="Test", public=True))
        self.assertEqual(self.form("/login", password="test").status_code, 200)
        res = self.form("/network", enabled="off")
        self.assertTrue(res.json["reconnect"])
        self.assertTrue(res.json["restart"])
        self.assertTrue((panel.ETC / "domain").exists())
        self.assertEqual(panel.network_config(), dict(domain="", proxy=""))
        self.assertEqual(self.request("/").status_code, 403)
        self.assertEqual(panel.create_app().test_client().get("/", base_url=DOMAIN,
                         environ_overrides=PROXY).status_code, 403)

    def test_installer_defaults(self):
        folder = Path(__file__).resolve().parent
        script = (folder / "install.sh").read_text(encoding="utf-8")
        self.assertNotIn("$proxy", script)
        self.assertNotIn("$domain", script)
        self.assertIn("Access it using the following URL:", script)
        self.assertIn("http://%s:8080", script)
        self.assertIn(":8080/health", script)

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
            # Use local assets as the HTTP response, keeping real SSH verification.
            run = subprocess.run
            def download(args, **kwargs):
                if args[0] == "curl":
                    dst = Path(args[args.index("-o") + 1])
                    self.assertIn(dst.name, ("kostki.json", "kostki.json.sig"))
                    dst.write_bytes((out / dst.name).read_bytes())
                    return
                return run(args, **kwargs)
            with patch.object(panel.subprocess, "run", side_effect=download):
                result = panel.read_release(trust)
                self.assertEqual(result["latest"], info["version"])
                self.assertEqual(result["changes"], info["changes"])
                self.assertTrue(result["changes"])
                raw = manifest.read_bytes()
                manifest.write_bytes(raw + b" ")
                with self.assertRaises(subprocess.CalledProcessError):
                    panel.read_release(trust)
                manifest.write_bytes(raw)
            archive = out / updater.ARCHIVE
            mask = os.umask(0o077)
            try:
                updater.unpack(archive, root / "app", info)
            finally:
                os.umask(mask)
            if os.name == "posix":
                self.assertEqual((root / "app").stat().st_mode & 0o777, 0o755)
            tools = out / updater.TOOLS_ARCHIVE
            updater.stage_tools(tools, root / "tools", info)
            for name in updater.TOOLS:
                self.assertEqual((root / "tools" / name).read_bytes(), build.normalized(build.HERE / name))
            tools.write_bytes(b"tampered tools")
            with self.assertRaises(ValueError):
                updater.stage_tools(tools, root / "untrusted", info)
            self.assertFalse((root / "untrusted").exists())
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
