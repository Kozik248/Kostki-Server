"""World maintenance, with a simulated service manager and real temporary files."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import updater as u


class WorldUpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.stage = base / "stage"
        (self.stage / "app").mkdir(parents=True)
        self.previous = (base / "old").resolve()
        self.previous.mkdir()
        self.dest = base / "new"
        self.events = []
        self.world = "active"
        self.current = Mock()
        self.current.resolve.return_value = self.previous
        for key, value in {
            "CURRENT": self.current, "WORLD_DATA": base, "record": Mock(),
            "state": lambda unit: self.world if unit == "world" else "active",
            "world_pid": lambda: "42", "game_command": Mock(side_effect=self.game),
            "world_service": self.service, "switch": self.switch,
            "restart": lambda units: self.events.append("restart"),
            "healthy": Mock(return_value=True)
        }.items():
            scope = patch.object(u, key, value)
            scope.start()
            self.addCleanup(scope.stop)

    def switch(self, target):
        self.events.append(target.name)
        self.current.resolve.return_value = target

    def service(self, action):
        self.events.append(action)
        self.world = "active" if action == "start" else "inactive"

    def game(self, operation, *args):
        self.events.append(operation)
        return True

    def deploy(self):
        return u.deploy(self.stage, self.dest, self.previous)

    def test_tools_rollback_with_panel(self):
        self.world = "inactive"
        self.assertFalse((self.stage / "backup").exists())
        tools = self.stage / "tools"
        (tools / "units").mkdir(parents=True)
        (tools / "units/test.service").write_bytes(b"new")
        (tools / "admin.py").write_bytes(b"new script")
        admin = self.stage / "admin"
        unit = self.stage / "test.service"
        admin.write_bytes(b"old script")
        u.healthy.return_value = False
        with patch.object(u, "TOOLS", {"admin.py": admin, "units/test.service": unit}), patch.object(u, "reload_units") as reload:
            with self.assertRaises(RuntimeError):
                u.deploy(self.stage, self.dest, self.previous, u.ToolChanges(self.stage))
        self.assertEqual(admin.read_bytes(), b"old script")
        self.assertFalse(unit.exists())
        self.assertEqual(reload.call_count, 2)
        self.assertEqual(self.current.resolve(), self.previous)

    def test_partial_tool_failure(self):
        self.world = "inactive"
        tools = self.stage / "tools"
        tools.mkdir()
        (tools / "admin.py").write_bytes(b"new")
        admin = self.stage / "admin"
        admin.write_bytes(b"old")
        with patch.object(u, "TOOLS", {"admin.py": admin, "action.sh": self.stage}):
            with self.assertRaises(ValueError):
                u.deploy(self.stage, self.dest, self.previous, u.ToolChanges(self.stage))
        self.assertEqual(admin.read_bytes(), b"old")
        self.assertEqual(self.events, [])

    def test_running(self):
        self.assertTrue(self.deploy())
        self.assertEqual(self.events, ["save", "stop", "release", "new", "restart",
                                       "before-start", "start", "ready"])
        calls = u.game_command.call_args_list
        self.assertEqual(calls[0].args[1:], calls[1].args[1:])

    def test_stopped(self):
        self.world = "inactive"
        self.assertFalse(self.deploy())
        self.assertEqual(self.events, ["new", "restart"])

    def test_no_save_confirmation(self):
        u.game_command.side_effect = [TimeoutError(), True]
        with self.assertRaises(TimeoutError):
            self.deploy()
        self.assertEqual(self.events, [])
        self.assertEqual(self.world, "active")
        self.assertEqual(u.game_command.call_args.args[0], "release")
        self.assertFalse(self.dest.exists())

    def test_pid_change(self):
        with patch.object(u, "world_pid", side_effect=["42", "43"]):
            with self.assertRaises(RuntimeError):
                self.deploy()
        self.assertEqual(self.events, ["save", "release"])

    def test_rollback_on_panel_failure(self):
        u.healthy.return_value = False
        with self.assertRaises(RuntimeError):
            self.deploy()
        self.assertEqual(self.events[-5:], ["old", "restart", "before-start", "start", "ready"])
        self.assertFalse(self.dest.exists())

    def test_rollback_on_load_failure(self):
        def simulate(operation, *args):
            if operation == "ready" and self.current.resolve() == self.dest:
                raise RuntimeError("load failed")
            return self.game(operation, *args)
        u.game_command.side_effect = simulate
        with self.assertRaisesRegex(RuntimeError, "load failed"):
            self.deploy()
        self.assertEqual(self.events[-6:], ["stop", "old", "restart", "before-start", "start", "ready"])
        self.assertEqual(self.world, "active")

    def test_old_game_and_stale_reply(self):
        with self.assertRaises(RuntimeError):
            u.world_io("save", "42", "a" * 32)
        (u.WORLD_DATA / "update.ready").write_text("42 auto_slot_1")
        (u.WORLD_DATA / "update.reply").write_text("saved 42 old 1234")
        with patch.object(u.time, "monotonic", side_effect=[0, 0, 46]), patch.object(u.time, "sleep"):
            with self.assertRaises(TimeoutError):
                u.world_io("save", "42", "a" * 32)
        u.world_io("release", "42", "b" * 32)
        self.assertTrue((u.WORLD_DATA / "update.request").exists())
        u.world_io("release", "42", "a" * 32)
        self.assertFalse((u.WORLD_DATA / "update.request").exists())
        self.assertFalse(u.world_io("ready", "43", ""))
        self.assertTrue(u.world_io("ready", "42", ""))
        with self.assertRaises(RuntimeError):
            u.world_io("before-start", "", "")
        (u.WORLD_DATA / "saves").mkdir()
        (u.WORLD_DATA / "saves/auto_slot_1.save").write_bytes(b"test")
        u.world_io("before-start", "", "")
        self.assertFalse(u.world_io("ready", "42", ""))

    def test_no_new_version_or_invalid_archive_never_interrupts(self):
        (self.previous / "VERSION").write_text("1.0.0")
        with patch.object(u, "RELEASES", self.stage), patch.object(u, "SIGNERS", self.previous / "VERSION"), \
                patch.object(u, "fetch"), patch.object(u, "verify") as verify, \
                patch.object(u, "unpack", side_effect=ValueError("invalid archive")):
            verify.return_value = {"version": "1.0.0"}
            u.main()
            verify.return_value = {"version": "1.1.0"}
            with self.assertRaisesRegex(ValueError, "invalid archive"):
                u.main()
        self.assertEqual(self.events, [])
