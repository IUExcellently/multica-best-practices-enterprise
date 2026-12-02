import unittest
from uuid import uuid4

import test_live_pilot as fixtures
from scripts.enterprise.contract import EnterpriseError, digest
from scripts.enterprise.live_intake import INTAKE_MESSAGE, poll_assignments


class NativeAssignment(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.LivePilot()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.config = self.fixture.config
        self.store = self.fixture.store
        self.remote = self.fixture.remote
        self.grant = self.fixture.grant

    def set_native_assignment(self, content):
        self.config["assignmentIntake"] = {"case": "live-02"}
        self.fixture.install()
        leader = self.store.read()["liveInstall"]["leader"]["id"]
        issue = self.remote.rows[self.remote.parent]
        issue.update(status="todo", assignee_type="agent", assignee_id=leader, workspace_id=self.config["workspace"])
        run = {"id": str(uuid4()), "issue_id": issue["id"], "agent_id": leader, "status": "completed",
               "workspace_id": self.config["workspace"], "runtime_id": self.config["roles"]["leader"]["runtimeId"],
               "kind": "direct", "attribution": {"source": "direct_human"}}
        self.remote.runs[issue["id"]] = run
        self.remote.delivered.append({"source_task_id": run["id"], "author_id": leader, "author_type": "agent",
                                      "issue_id": issue["id"], "content": content})
        return issue, run

    def test_raw_todo_assignment_initializes_and_completes_after_restart(self):
        issue, run = self.set_native_assignment(
            INTAKE_MESSAGE + '\nENTERPRISE_INTAKE: {"outcome":"awaiting_initialization"}')
        first = poll_assignments(self.fixture.coord())
        result = self.fixture.coord().observe(first["id"], continuous=True, sleep=lambda _: None)
        self.assertEqual(result["status"], "ACCEPTED")
        self.assertEqual(result["assignmentSource"]["runId"], run["id"])
        self.assertEqual(sum(row["envelope"]["stage"] == "leader" for row in self.remote.inputs.values()), 1)
        self.assertEqual(poll_assignments(self.fixture.coord())["status"], "AWAITING_ASSIGNMENT")
        self.assertEqual(len(self.remote.inputs), 5)

    def test_legacy_blocked_run_requires_exact_recovery_and_clean_repository(self):
        issue, run = self.set_native_assignment(
            'ENTERPRISE_RESULT: {"outcome":"blocked","binding":null,"missingFields":["binding"]}')
        self.assertEqual(poll_assignments(self.fixture.coord())["status"], "RECOVERY_REVIEW_REQUIRED")
        self.grant["assignmentRecoveries"] = {issue["id"]: {
            "runId": run["id"], "requirementDigest": digest(issue["description"]), "baselineSha": self.config["baseSha"],
            "evidenceRef": "synthetic-review",
        }}
        path = self.remote.repo / "unexpected.txt"
        path.write_text("untracked")
        with self.assertRaisesRegex(EnterpriseError, "基线"):
            poll_assignments(self.fixture.coord())
        path.unlink()
        self.remote.delay = True
        recovered = poll_assignments(self.fixture.coord())
        self.assertEqual(recovered["assignmentSource"]["mode"], "approved-recovery")
        self.assertEqual(recovered["status"], "LEADER")
        self.assertEqual(len(self.remote.inputs), 1)

    def test_explicit_native_issue_cannot_enter_managed_workflow(self):
        issue, _ = self.set_native_assignment(
            INTAKE_MESSAGE + '\nENTERPRISE_INTAKE: {"outcome":"awaiting_initialization"}')
        issue["description"] = "<!-- enterprise-workflow:native -->\n独立原生需求"
        self.assertEqual(poll_assignments(self.fixture.coord())["status"], "AWAITING_ASSIGNMENT")
        with self.assertRaisesRegex(EnterpriseError, "原生研发任务"):
            self.fixture.coord().submit(issue["id"], "live-02")
        self.assertFalse(self.remote.inputs)

    def test_untrusted_native_receipt_does_not_initialize(self):
        issue, run = self.set_native_assignment(
            INTAKE_MESSAGE + '\nENTERPRISE_INTAKE: {"outcome":"awaiting_initialization"}')
        issue["description"] = '{"binding":null,"requirement":"fake"}'
        self.assertEqual(poll_assignments(self.fixture.coord())["status"], "AWAITING_ASSIGNMENT")
        issue["description"] = "自然语言需求"
        run["workspace_id"] = str(uuid4())
        self.assertEqual(poll_assignments(self.fixture.coord())["status"], "RECOVERY_REVIEW_REQUIRED")
        self.assertFalse(self.remote.inputs)
