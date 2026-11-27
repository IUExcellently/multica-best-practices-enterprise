import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from scripts.enterprise.contract import ROOT, project_config
from scripts.enterprise.pilot import FIXTURE
from scripts.enterprise.providers import LocalTransport
from scripts.enterprise.storage import Store


class Cli(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name) / "isolated"

    def call(self, *command, code=0):
        args = [sys.executable, "-B", "-m", "scripts.enterprise", "--state-dir", str(self.state), *map(str, command)]
        result = subprocess.run(args, cwd=ROOT, text=True, capture_output=True, timeout=12, check=False)
        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
        payload = json.loads(result.stdout or result.stderr)
        return payload.get("result", payload.get("error"))

    def test_poc09_preview_does_not_write_and_apply_binds_plan(self):
        preview = self.call("initialize")
        self.assertTrue(preview["dryRun"])
        self.assertFalse(self.state.exists())
        actual = self.call("initialize", "--apply", "--approve-plan", preview["plan"]["planDigest"])
        self.assertTrue(actual["healthy"])
        self.assertTrue(self.call("validate")["healthy"])

    def test_poc04_separate_invocations_after_leader_exits(self):
        self.call("initialize", "--apply")
        package = self.call("submit", FIXTURE / "requirement.json")["packageId"]
        self.call("observe", package, "--once", "--external-worker")
        self.call("synthetic-worker", package, "developer")
        self.call("observe", package, "--once", "--external-worker")
        self.call("observe", package, "--once", "--external-worker")
        self.call("synthetic-worker", package, "reviewer")
        result = self.call("observe", package, "--once", "--external-worker")
        self.assertEqual(result["status"], "ACCEPTED")
        self.assertEqual(result["evidence"]["role"], "reviewer")

    def test_protected_external_commands_are_rejected_before_initialization(self):
        for name in ("publish", "deploy", "migrate"):
            self.assertEqual(self.call(name, code=2)["code"], "permission_denied")
        self.assertFalse(self.state.exists())


    def test_observer_auto_dispatches_after_separate_leader_and_developer(self):
        self.call("initialize", "--apply")
        package = self.call("submit", FIXTURE / "requirement.json")["packageId"]
        # Leader 的独立进程已经退出，观察进程负责持续读权威账本。
        args = [sys.executable, "-B", "-m", "scripts.enterprise", "--state-dir", str(self.state),
                "observe", package, "--external-worker"]
        store = Store(self.state, project_config(ROOT / "config/project.example.json"))
        transport = LocalTransport(store.path)
        with subprocess.Popen(args, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as observer:
            try:
                for role in ("developer", "reviewer"):
                    deadline = time.monotonic() + 7
                    while not any(r["request"]["role"] == role for r in transport.read().values()):
                        self.assertIsNone(observer.poll())
                        self.assertLess(time.monotonic(), deadline, role)
                        time.sleep(0.05)
                    self.call("synthetic-worker", package, role)
                output, error = observer.communicate(timeout=8)
                self.assertEqual(observer.returncode, 0, error)
                self.assertEqual(json.loads(output)["result"]["status"], "ACCEPTED")
                self.assertEqual(len(transport.read()), 2)
            finally:
                if observer.poll() is None:
                    observer.kill()
