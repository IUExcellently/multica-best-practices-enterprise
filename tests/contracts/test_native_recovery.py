import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from scripts.enterprise.contract import EnterpriseError, digest
from scripts.enterprise.live_intake import NATIVE_MODE
from scripts.enterprise.native import reconcile_step
from scripts.enterprise.native_recovery import resume
from scripts.enterprise.storage import Store


class NativeRecovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.uid = lambda i: f"00000000-0000-4000-8000-{i:012d}"
        workspace, project, self.parent, self.child, self.actor, self.old, self.new = map(self.uid, range(1, 8))
        self.store = Store(temp.name, {"workspaceRef": workspace, "projectRef": project}, create=True)
        self.checkpoint = {"facts": {"ownership": "native", "issueRef": "SYN-1", "revision": 1,
                                     "scope": ["frontend"], "risk": "low", "intent": "development",
                                     "roleProfile": "pilot"},
                           "stage": "implement-developer", "attempt": 0, "readbackComplete": True,
                           "unknownWrite": False, "passedDependencies": ["design-ready"], "children": []}
        key = reconcile_step(self.checkpoint)["actionKey"]
        self.grant = {"workspace": workspace, "project": project, "parent": self.parent, "child": self.child,
                      "sourceRun": self.old, "actionKey": key, "agent": self.actor, "knownRuns": [self.old],
                      "nativeBehaviorRef": "fixture", "managedOwnershipChecked": True,
                      "expiresAt": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}
        self.source = {"status": "completed", "id": self.old, "workspace_id": workspace,
                       "issue_id": self.child, "agent_id": self.actor}
        self.checkpoint["children"] = [{"actionKey": key, "role": "developer", "issueRef": "SYN-1",
                                        "childId": self.child, "actorId": self.actor, "activeRuns": [], "retries": 0,
                                        "previousRunEnded": True, "previousRun": self.source,
                                        "recoveryCheckpoint": {"effectsKnown": True, "safeResume": True}}]
        self.grant["checkpointDigest"] = digest(self.checkpoint)
        self.root = {"id": self.parent, "description": NATIVE_MODE + "\nFixture", "identifier": "SYN-1"}
        self.item = {"parent_issue_id": self.parent, "assignee_id": self.actor, "status": "in_progress",
                     "metadata": {"enterpriseNativeActionKey": key}}
        self.remote = Mock()
        self.remote.config = {"workspace": workspace, "project": project}
        self.remote.issue.side_effect = {self.parent: self.root, self.child: self.item}.__getitem__
        self.rows = [self.source]
        self.remote.runs.side_effect = lambda _: self.rows.copy()
        self.remote.call.side_effect = self.rerun

    def rerun(self, *args, **kwargs):
        self.assertEqual(args, ("issue", "rerun-task", self.old, "--issue", self.child))
        self.assertEqual(kwargs, {"write": True})
        self.rows.append({**self.source, "id": self.new, "status": "queued"})
        return {"run_id": self.new}

    def test_reuses_one_approved_child_run(self):
        first = resume(self.remote, self.store, self.checkpoint, self.grant)
        self.assertEqual(first["runId"], self.new)
        again = resume(self.remote, self.store, self.checkpoint, self.grant)
        self.assertEqual(again["runId"], self.new)
        self.remote.call.assert_called_once()

    def test_unknown_native_receipt_is_never_replayed(self):
        def lost(*args, **kwargs):
            self.rerun(*args, **kwargs)
            raise EnterpriseError("unknown_outcome", "fixture")

        self.remote.call.side_effect = lost
        for _ in range(2):
            with self.assertRaises(EnterpriseError):
                resume(self.remote, self.store, self.checkpoint, self.grant)
        self.remote.call.assert_called_once()

    def test_managed_and_mismatched_action_cannot_resume(self):
        self.root["metadata"] = {"enterpriseWorkflow": "managed"}
        with self.assertRaises(EnterpriseError):
            resume(self.remote, self.store, self.checkpoint, self.grant)
        self.root.pop("metadata")
        self.item["metadata"] = {"enterpriseNativeActionKey": "foreign"}
        with self.assertRaises(EnterpriseError):
            resume(self.remote, self.store, self.checkpoint, self.grant)
        self.remote.call.assert_not_called()
