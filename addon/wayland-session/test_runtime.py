#!/usr/bin/env python3
"""Guard tests for a compositor entry: refuse stale or unintended deployment."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location("session_runtime", Path(__file__).with_name("runtime.py"))
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


class DeploymentGuards(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.root_patch = patch.object(runtime, "ROOT", self.root)
        self.root_patch.start()
        payload = self.root / "component"
        payload.write_bytes(b"tested component")
        self.data = {"root": str(self.root), "owner_uid": os.getuid(), "packages": {"libkwin6": "pinned"},
                     "files": {str(payload): hashlib.sha256(payload.read_bytes()).hexdigest()}}
        self.save()

    def save(self):
        (self.root / "manifest.json").write_text(json.dumps(self.data))

    def tearDown(self):
        self.root_patch.stop(); self.temp.cleanup()

    @patch.object(runtime.subprocess, "check_output", return_value="pinned")
    def test_valid_payload(self, _command):
        self.assertEqual(runtime.check(), self.data)

    @patch.object(runtime.subprocess, "check_output", return_value="new-version")
    def test_abi_upgrade_refused(self, _command):
        with self.assertRaisesRegex(RuntimeError, "系统版本已改变"): runtime.check()

    @patch.object(runtime.subprocess, "check_output", return_value="pinned")
    def test_changed_binary_refused(self, _command):
        (self.root / "component").write_bytes(b"different component")
        with self.assertRaisesRegex(RuntimeError, "组件缺失或已改变"): runtime.check()

    def test_other_user_refused(self):
        self.data["owner_uid"] += 1; self.save()
        with self.assertRaisesRegex(RuntimeError, "只供准备它的用户"): runtime.check()

    @patch.object(runtime, "check", return_value={})
    @patch.object(runtime.subprocess, "Popen")
    def test_cannot_take_over_running_desktop(self, popen, _check):
        for env in ({"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"},
                    {"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0"}):
            with patch.dict(os.environ, env, clear=True):
                with self.assertRaisesRegex(RuntimeError, "不会替换"):
                    runtime.start(SimpleNamespace(nested=None, smoke=False))
        popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
