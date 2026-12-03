import copy
import hashlib
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

from scripts.enterprise.assembly_apply import execute_plan, rollback_plan
from scripts.enterprise.assembly_inventory import read_private, write_private
from scripts.enterprise.assembly_lifecycle import VERSION, agent_guard, operation
from scripts.enterprise.contract import EnterpriseError, digest
from scripts.enterprise.storage import Store

AGENT = "00000000-0000-4000-8000-000000000001"
WS = "00000000-0000-4000-8000-000000000002"
PROJECT = "00000000-0000-4000-8000-000000000003"


class Initializer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve()
        self.binary = self.path / "fixture-cli"
        self.binary.write_bytes(b"fixture")
        self.store = Store(self.path, {"workspaceRef": WS, "projectRef": "initializer-workspace"}, create=True)
        self.scope = {"profile": "fixture", "workspace": WS, "project": PROJECT}
        self.agent = {"id": AGENT, "instructions": "old", "runtime_id": "runtime", "runtime_bound": True,
                      "model": "selected-by-operator", "permission_mode": "private", "status": "idle", "bindings": {}}
        self.snapshot = {"scope": self.scope, "allIssueRunsRead": True, "agents": {AGENT: self.agent},
                         "skills": {}, "squads": {}, "issues": {}, "runs": {}}
        self.remote = Mock()
        self.remote.binary = self.binary
        self.remote.config = self.scope
        self.remote.call.side_effect = self.change_instructions
        action = operation("agent-instructions", AGENT, "old", "new", agent=agent_guard(self.agent), requiredSkills={})
        self.plan = self.make_plan(action)

    def make_plan(self, *actions):
        body = {"scope": self.scope, "cliSha256": hashlib.sha256(self.binary.read_bytes()).hexdigest(),
                "version": VERSION, "starter": "software-development", "operation": "upgrade",
                "actions": [{**row, "actionId": digest(row)} for row in actions]}
        return {**body, "planDigest": digest(body)}

    def grant(self, plan):
        return {"scope": self.scope, "planDigest": plan["planDigest"], "cliSha256": plan["cliSha256"],
                "expiresAt": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                "privateAssetsApproved": True, "actionIds": [row["actionId"] for row in plan["actions"]]}

    def read(self, remote, project, platform):
        self.assertEqual(project, PROJECT)
        self.assertFalse(platform)
        return copy.deepcopy(self.snapshot)

    def change_instructions(self, *command, **kwargs):
        self.assertEqual(command[:4], ("agent", "update", AGENT, "--instructions"))
        self.assertEqual(kwargs, {"write": True})
        self.agent["instructions"] = command[4]

    def run_plan(self, plan, grant=None):
        chosen = grant or self.grant(plan)
        return execute_plan(self.remote, self.store, plan, lambda: chosen, read=self.read)

    def test_exact_apply_repeat_and_ownership_scoped_rollback(self):
        result = self.run_plan(self.plan)
        self.assertEqual(result["runtimeValidation"], "not-run")
        self.assertEqual(self.agent["instructions"], "new")
        self.run_plan(self.plan)
        self.remote.call.assert_called_once()
        inverse = rollback_plan(self.plan, self.store, "uninstall")
        self.assertEqual([row["kind"] for row in inverse["actions"]], ["agent-instructions"])
        self.run_plan(inverse)
        self.assertEqual(self.agent["instructions"], "old")
        self.assertEqual(self.agent["model"], "selected-by-operator")

    def test_rc1_confirmed_action_remains_rollbackable(self):
        legacy = {**self.plan, "version": "2.1.0-rc.1"}
        legacy["planDigest"] = digest({key: value for key, value in legacy.items() if key != "planDigest"})
        self.run_plan(legacy)
        inverse = rollback_plan(legacy, self.store)
        self.run_plan(inverse)
        self.assertEqual(self.agent["instructions"], "old")

    def test_unknown_outcome_reconciles_without_repeat(self):
        def lost(*command, **kwargs):
            self.change_instructions(*command, **kwargs)
            raise EnterpriseError("unknown_outcome", "fixture lost receipt")

        self.remote.call.side_effect = lost
        with self.assertRaises(EnterpriseError):
            self.run_plan(self.plan)
        with self.assertRaisesRegex(EnterpriseError, "未回读"):
            rollback_plan(self.plan, self.store)
        self.run_plan(self.plan)
        self.remote.call.assert_called_once()

    def test_todo_and_drift_block_without_write(self):
        self.snapshot["issues"]["fixture"] = {"assignee_id": AGENT, "status": "todo"}
        with self.assertRaisesRegex(EnterpriseError, "运行状态"):
            self.run_plan(self.plan)
        self.snapshot["issues"].clear()
        self.agent["model"] = "manually-changed"
        with self.assertRaises(EnterpriseError):
            self.run_plan(self.plan)
        self.remote.call.assert_not_called()

    def test_scope_approval_and_private_snapshot(self):
        grant = self.grant(self.plan)
        grant["privateAssetsApproved"] = False
        with self.assertRaises(EnterpriseError):
            self.run_plan(self.plan, grant)
        self.remote.call.assert_not_called()
        output = write_private(self.path / "snapshot.json", self.snapshot)
        self.assertEqual(output.stat().st_mode & 0o777, 0o600)
        self.assertEqual(read_private(output), self.snapshot)
        with self.assertRaises(EnterpriseError):
            write_private(output, {})

    def test_skill_creation_needs_platform_identity_before_it_can_be_uninstalled(self):
        skill_id = "00000000-0000-4000-8000-000000000004"
        data = {"content": "---\nname: fixture\n---\n", "files": {"reference.md": "private fixture"}}
        plan = self.make_plan(operation("skill-import", "fixture", None, data, origin="company-local"))

        def send(*command, **kwargs):
            if command[:2] == ("skill", "import"):
                self.snapshot["skills"][skill_id] = {"id": skill_id, "name": "fixture", **data, "revision": 1}
                return {"skill": {"id": skill_id}}
            self.assertEqual(command, ("skill", "delete", skill_id, "--yes"))
            self.snapshot["skills"].pop(skill_id)

        self.remote.call.side_effect = send
        self.run_plan(plan)
        inverse = rollback_plan(plan, self.store)
        self.assertEqual(inverse["actions"][0]["target"], skill_id)
        self.agent["bindings"] = {skill_id: True}
        with self.assertRaises(EnterpriseError):
            self.run_plan(inverse)
        self.assertIn(skill_id, self.snapshot["skills"])
        self.agent["bindings"] = {}
        self.run_plan(inverse)
        self.assertNotIn(skill_id, self.snapshot["skills"])
